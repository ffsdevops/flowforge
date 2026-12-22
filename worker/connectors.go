package main

import (
	"bytes"
	"context"
	"encoding/csv"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"os"
	"strings"
	"sync"
	"time"
)

type circuit struct {
	failures int
	until    time.Time
}

var circuits = map[string]circuit{}
var mu sync.Mutex

func send(req *http.Request) (*http.Response, error) {
	host := req.URL.Host
	mu.Lock()
	blocked := time.Now().Before(circuits[host].until)
	mu.Unlock()
	if blocked {
		return nil, fmt.Errorf("circuit open for %s", host)
	}
	client := &http.Client{CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
	res, err := client.Do(req)
	mu.Lock()
	defer mu.Unlock()
	if err != nil || res.StatusCode >= 500 {
		b := circuits[host]
		b.failures++
		if b.failures >= 3 {
			b.until = time.Now().Add(20 * time.Second)
			b.failures = 0
		}
		circuits[host] = b
	} else {
		delete(circuits, host)
	}
	if err != nil {
		return nil, fmt.Errorf("request failed for %s", host)
	}
	return res, nil
}
func notify(ctx context.Context, t Task) (any, error) {
	kind := t.Node.Type
	host, field, prefix := "hooks.slack.com", "text", "/services/"
	if kind == "discord" {
		host, field, prefix = "discord.com", "content", "/api/webhooks/"
	}
	u, err := url.Parse(os.Getenv(strings.ToUpper(kind) + "_WEBHOOK_URL"))
	if err != nil || u.Scheme != "https" || u.Host != host || u.User != nil || !strings.HasPrefix(u.Path, prefix) {
		return nil, fmt.Errorf("configure %s webhook in worker environment", kind)
	}
	msg, _ := t.Node.Config["text"].(string)
	if msg == "" || len(msg) > 2000 {
		return nil, fmt.Errorf("invalid message length")
	}
	payload := map[string]any{field: msg}
	if kind == "discord" {
		payload["allowed_mentions"] = map[string]any{"parse": []string{}}
	}
	body, _ := json.Marshal(payload)
	req, err := http.NewRequestWithContext(ctx, "POST", u.String(), bytes.NewReader(body))
	if err != nil {
		return nil, fmt.Errorf("invalid webhook")
	}
	req.Header.Set("Content-Type", "application/json")
	r, err := send(req)
	if err != nil {
		return nil, err
	}
	defer r.Body.Close()
	if r.StatusCode >= 300 {
		return nil, fmt.Errorf("delivery status %d", r.StatusCode)
	}
	return "delivered", nil
}
func readCSV(t Task) (any, error) {
	key, _ := t.Node.Config["key"].(string)
	raw, ok := t.Input[key].(string)
	if !ok || len(raw) > 65536 {
		return nil, fmt.Errorf("expected CSV string up to 64 KiB")
	}
	return csv.NewReader(strings.NewReader(raw)).ReadAll()
}

func connectorRequest(ctx context.Context, method, address string, body any, key string) (*http.Request, error) {
	var payload io.Reader
	if method == http.MethodPost && body != nil {
		data, err := json.Marshal(body)
		if err != nil {
			return nil, err
		}
		payload = bytes.NewReader(data)
	}
	req, err := http.NewRequestWithContext(ctx, method, address, payload)
	if err != nil {
		return nil, err
	}
	if payload != nil {
		req.Header.Set("Content-Type", "application/json")
	}
	req.Header.Set("Idempotency-Key", key)
	return req, nil
}
