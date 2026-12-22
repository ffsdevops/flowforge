package main

import (
	"context"
	"io"
	"testing"
)

func TestCondition(t *testing.T) {
	v, e := execute(context.Background(), Task{Node: Node{Type: "condition", Config: map[string]any{"key": "approved", "equals": true}}, Input: map[string]any{"approved": true}})
	if e != nil || v != true {
		t.Fatalf("unexpected result %v %v", v, e)
	}
}
func TestHTTPDefaultDeny(t *testing.T) {
	t.Setenv("HTTP_ALLOWED_HOSTS", "")
	_, e := execute(context.Background(), Task{Node: Node{Type: "http_request", Config: map[string]any{"url": "https://example.com"}}})
	if e == nil {
		t.Fatal("expected denied host")
	}
}
func TestCSV(t *testing.T) {
	v, err := execute(context.Background(), Task{Node: Node{Type: "csv", Config: map[string]any{"key": "file"}}, Input: map[string]any{"file": "a,b\n1,2"}})
	if err != nil || v.([][]string)[1][1] != "2" {
		t.Fatal(v, err)
	}
}
func TestWebhookGuard(t *testing.T) {
	t.Setenv("SLACK_WEBHOOK_URL", "https://example.com/services/secret")
	_, err := execute(context.Background(), Task{Node: Node{Type: "slack"}})
	if err == nil {
		t.Fatal("expected invalid host")
	}
}

func TestConnectorRequestBody(t *testing.T) {
	for _, tc := range []struct {
		method string
		body   any
		want   string
	}{
		{"GET", nil, ""}, {"GET", "unused", ""}, {"POST", nil, ""}, {"POST", map[string]int{"id": 7}, `{"id":7}`},
	} {
		req, err := connectorRequest(context.Background(), tc.method, "https://example.com", tc.body, "run:step")
		if err != nil {
			t.Fatal(err)
		}
		if req.Header.Get("Idempotency-Key") != "run:step" {
			t.Fatal("missing idempotency key")
		}
		if tc.want == "" {
			if req.Body != nil || req.Header.Get("Content-Type") != "" {
				t.Errorf("%s unexpectedly sent a body", tc.method)
			}
			continue
		}
		data, err := io.ReadAll(req.Body)
		if err != nil || string(data) != tc.want || req.Header.Get("Content-Type") != "application/json" {
			t.Errorf("unexpected payload %q (%v)", data, err)
		}
	}
}
