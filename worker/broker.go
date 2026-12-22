package main

import (
	"encoding/json"
	amqp "github.com/rabbitmq/amqp091-go"
	"log"
	"os"
	"time"
)

func heartbeat(n int) {
	host, _ := os.Hostname()
	for {
		var out any
		if err := api("/internal/heartbeat", map[string]any{"name": host, "slots": n}, &out); err != nil {
			log.Print(err)
		}
		time.Sleep(5 * time.Second)
	}
}
func consume(addr string) error {
	conn, err := amqp.Dial(addr)
	if err != nil {
		return err
	}
	defer conn.Close()
	ch, err := conn.Channel()
	if err != nil {
		return err
	}
	defer ch.Close()
	if err = ch.Qos(1, 0, false); err != nil {
		return err
	}
	deliveries, err := ch.Consume("flow.ready", "", false, false, false, false, nil)
	if err != nil {
		return err
	}
	for d := range deliveries {
		var ref map[string]string
		if json.Unmarshal(d.Body, &ref) != nil || ref["run"] == "" || ref["node"] == "" {
			d.Reject(false)
			continue
		}
		var t *Task
		if err = api("/internal/claim", ref, &t); err != nil {
			return err
		}
		if err = d.Ack(false); err != nil {
			return err
		}
		if t != nil {
			process(t)
		}
	}
	return nil
}
