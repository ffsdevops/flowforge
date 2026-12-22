package main

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"log"
	"net/http"
	"net/url"
	"os"
	"reflect"
	"strconv"
	"strings"
	"time"
)

type Node struct {
	ID      string         `json:"id"`
	Type    string         `json:"type"`
	Config  map[string]any `json:"config"`
	Timeout int            `json:"timeout_seconds"`
}
type Task struct {
	Remote  bool           `json:"remote"`
	Attempt int            `json:"attempt"`
	RunID   string         `json:"run_id"`
	Node    Node           `json:"node"`
	Lease   string         `json:"lease_token"`
	Input   map[string]any `json:"input"`
	Outputs map[string]any `json:"outputs"`
}

func env(k, d string) string {
	if v := os.Getenv(k); v != "" {
		return v
	}
	return d
}
func api(path string, body any, dest any) error {
	b, _ := json.Marshal(body)
	req, _ := http.NewRequest("POST", env("API_URL", "http://localhost:8000")+path, bytes.NewReader(b))
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("Authorization", "Bearer "+env("FLOWFORGE_TOKEN", "local-development-only"))
	res, e := (&http.Client{Timeout: 10 * time.Second}).Do(req)
	if e != nil {
		return e
	}
	defer res.Body.Close()
	if res.StatusCode >= 300 {
		return fmt.Errorf("API status %d", res.StatusCode)
	}
	return json.NewDecoder(res.Body).Decode(dest)
}
func execute(ctx context.Context, t Task) (any, error) {
	if t.Remote {
		var out any
		err := api("/internal/provider/"+t.RunID+"/"+t.Node.ID, map[string]string{"lease": t.Lease}, &out)
		return out, err
	}
	c := t.Node.Config
	switch t.Node.Type {
	case "slack", "discord":
		return notify(ctx, t)
	case "csv":
		return readCSV(t)
	case "trigger":
		return t.Input, nil
	case "transform":
		if v, ok := c["value"]; ok {
			return v, nil
		}
		return t.Outputs, nil
	case "condition":
		key, _ := c["key"].(string)
		v := t.Input[key]
		if source, ok := c["source"].(string); ok && source != "" {
			v = t.Outputs[source]
		}
		return reflect.DeepEqual(v, c["equals"]), nil
	case "flaky":
		if t.Attempt == 1 {
			return nil, fmt.Errorf("simulated transient failure")
		}
		return "recovered", nil
	case "json":
		source, _ := c["source"].(string)
		raw := t.Outputs[source]
		if m, ok := raw.(map[string]any); ok {
			raw = m["body"]
		}
		var data any
		str, ok := raw.(string)
		if !ok || json.Unmarshal([]byte(str), &data) != nil {
			return nil, fmt.Errorf("expected JSON string")
		}
		return data, nil
	case "delay":
		s, _ := c["seconds"].(float64)
		if s < 0 || s > 60 {
			return nil, fmt.Errorf("invalid delay")
		}
		select {
		case <-ctx.Done():
			return nil, ctx.Err()
		case <-time.After(time.Duration(s * float64(time.Second))):
			return "done", nil
		}
	case "fail":
		return nil, fmt.Errorf("intentional failure")
	case "http_request":
		raw, _ := c["url"].(string)
		u, e := url.Parse(raw)
		if e != nil || u.Scheme != "https" || u.User != nil || u.Host == "" {
			return nil, fmt.Errorf("HTTPS URL required")
		}
		allowed := false
		for _, h := range strings.Split(os.Getenv("HTTP_ALLOWED_HOSTS"), ",") {
			if h != "" && strings.EqualFold(strings.TrimSpace(h), u.Host) {
				allowed = true
			}
		}
		if !allowed {
			return nil, fmt.Errorf("destination not allowlisted")
		}
		method, _ := c["method"].(string)
		if method == "" {
			method = "GET"
		}
		if method != "GET" && method != "POST" {
			return nil, fmt.Errorf("unsupported HTTP method")
		}
		b, _ := json.Marshal(c["body"])
		req, e := http.NewRequestWithContext(ctx, method, u.String(), bytes.NewReader(b))
		if e != nil {
			return nil, e
		}
		req.Header.Set("Content-Type", "application/json")
		req.Header.Set("Idempotency-Key", t.RunID+":"+t.Node.ID)
		res, e := send(req)
		if e != nil {
			return nil, e
		}
		defer res.Body.Close()
		data, e := io.ReadAll(io.LimitReader(res.Body, 65537))
		if e != nil || len(data) > 65536 {
			return nil, fmt.Errorf("response too large or unreadable")
		}
		if res.StatusCode >= 300 {
			return nil, fmt.Errorf("HTTP %d", res.StatusCode)
		}
		return map[string]any{"status": res.StatusCode, "body": string(data)}, nil
	}
	return nil, fmt.Errorf("unknown connector")
}
func loop() {
	if addr := os.Getenv("AMQP_URL"); addr != "" {
		for {
			if err := consume(addr); err != nil {
				log.Print(err)
			}
			time.Sleep(2 * time.Second)
		}
	}
	for {
		var t *Task
		if e := api("/internal/claim", nil, &t); e != nil {
			log.Print(e)
			time.Sleep(time.Second)
			continue
		}
		if t == nil {
			time.Sleep(400 * time.Millisecond)
			continue
		}
		process(t)
	}
}
func process(t *Task) {
	ctx, cancel := context.WithTimeout(context.Background(), time.Duration(t.Node.Timeout)*time.Second)
	out, e := execute(ctx, *t)
	cancel()
	p := map[string]any{"lease_token": t.Lease, "success": e == nil, "output": out}
	if e != nil {
		p["error"] = e.Error()
	}
	var result any
	if e := api("/internal/result/"+t.RunID+"/"+url.PathEscape(t.Node.ID), p, &result); e != nil {
		log.Print(e)
	}
}
func main() {
	n, e := strconv.Atoi(env("WORKER_CONCURRENCY", "4"))
	if e != nil || n < 1 || n > 64 {
		log.Fatal("invalid concurrency")
	}
	go heartbeat(n)
	for i := 0; i < n; i++ {
		go loop()
	}
	select {}
}
