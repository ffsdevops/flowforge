// Windows launcher for the local FlowForge developer preview.
package main

import (
	"crypto/rand"
	"encoding/hex"
	"fmt"
	"io"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"time"
)

func run(args ...string) error {
	c := exec.Command("docker", args...)
	c.Stdout = os.Stdout
	c.Stderr = os.Stderr
	c.Stdin = os.Stdin
	return c.Run()
}
func dockerReady() bool {
	return exec.Command("docker", "info", "--format", "{{.ServerVersion}}").Run() == nil
}
func waitFor(d time.Duration, check func() bool) bool {
	end := time.Now().Add(d)
	for time.Now().Before(end) {
		if check() {
			return true
		}
		time.Sleep(2 * time.Second)
	}
	return false
}
func start() error {
	exe, err := os.Executable()
	if err != nil {
		return err
	}
	if err = os.Chdir(filepath.Dir(exe)); err != nil {
		return err
	}
	if _, err = os.Stat("compose.yaml"); err != nil {
		return fmt.Errorf("extract the project first and keep this executable beside compose.yaml: %w", err)
	}
	if _, err = exec.LookPath("docker"); err != nil {
		return fmt.Errorf("Docker CLI not found. Install the Docker CLI and Compose v2")
	}
	if !dockerReady() {
		fmt.Println("Waiting for Docker Desktop or Rancher Desktop with dockerd enabled...")
		desktop := filepath.Join(os.Getenv("ProgramFiles"), "Docker", "Docker", "Docker Desktop.exe")
		if _, err = os.Stat(desktop); err == nil {
			_ = exec.Command(desktop).Start()
		}
		if !waitFor(3*time.Minute, dockerReady) {
			return fmt.Errorf("Docker is not ready. Check the container engine and try again")
		}
	}
	if len(os.Args) > 1 && os.Args[1] == "--stop" {
		return run("compose", "stop")
	}
	if _, err = os.Stat(".env"); os.IsNotExist(err) {
		b, e := os.ReadFile(".env.example")
		if e != nil {
			return e
		}
		for _, placeholder := range []string{"local-development-only", "local-demo-password", "local-broker", "local-monitor", "local-worker", "local-metrics"} {
			secret := make([]byte, 24)
			if _, e = rand.Read(secret); e != nil {
				return e
			}
			b = []byte(strings.ReplaceAll(string(b), placeholder, hex.EncodeToString(secret)))
		}
		if e = os.WriteFile(".env", b, 0600); e != nil {
			return e
		}
	} else if err != nil {
		return err
	}
	if err = ensureServiceTokens(".env"); err != nil {
		return err
	}
	fmt.Println("Building FlowForge. The first run may take several minutes after image downloads.")
	if err = run("compose", "--progress", "plain", "up", "-d", "--build", "--scale", "worker=2"); err != nil {
		_ = run("compose", "ps", "-a")
		return err
	}
	fmt.Println("Waiting for the API...")
	client := &http.Client{Timeout: 2 * time.Second}
	if !waitFor(2*time.Minute, func() bool {
		r, e := client.Get("http://127.0.0.1:8000/api/v1/health")
		if e != nil {
			return false
		}
		defer r.Body.Close()
		b, _ := io.ReadAll(io.LimitReader(r.Body, 4096))
		return r.StatusCode == 200 && strings.Contains(string(b), `"ok"`)
	}) {
		_ = run("compose", "ps", "-a")
		return fmt.Errorf("API did not become ready. Check docker compose logs")
	}
	fmt.Println("FlowForge is available at http://127.0.0.1:8000")
	if err = exec.Command("rundll32.exe", "url.dll,FileProtocolHandler", "http://127.0.0.1:8000").Start(); err != nil {
		fmt.Println("Open the address manually in your browser.")
	}
	return nil
}
func main() {
	fmt.Println("FlowForge Launcher")
	if err := start(); err != nil {
		fmt.Fprintln(os.Stderr, "Error:", err)
		fmt.Println("Press Enter to close.")
		fmt.Scanln()
		os.Exit(1)
	}
}

func ensureServiceTokens(path string) error {
	data, err := os.ReadFile(path)
	if err != nil {
		return err
	}
	keys := map[string]bool{}
	for _, line := range strings.Split(string(data), "\n") {
		name, _, ok := strings.Cut(line, "=")
		if ok {
			keys[strings.TrimSpace(name)] = true
		}
	}
	for _, name := range []string{"WORKER_TOKEN", "METRICS_TOKEN"} {
		if keys[name] {
			continue
		}
		secret := make([]byte, 24)
		if _, err = rand.Read(secret); err != nil {
			return err
		}
		file, err := os.OpenFile(path, os.O_APPEND|os.O_WRONLY, 0600)
		if err != nil {
			return err
		}
		_, err = fmt.Fprintf(file, "\n%s=%x\n", name, secret)
		closeErr := file.Close()
		if err != nil {
			return err
		}
		if closeErr != nil {
			return closeErr
		}
	}
	return nil
}
