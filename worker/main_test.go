package main

import (
	"context"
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
