//go:build ignore

// Minimal validation for registry.json (stdlib only). Run with: go run verify.go
package main

import (
	"encoding/json"
	"fmt"
	"os"
	"regexp"
)

type entry struct {
	ID            string `json:"id"`
	Name          string `json:"name"`
	NameZH        string `json:"name_zh"`
	Author        string `json:"author"`
	Description   string `json:"description"`
	DescriptionZH string `json:"description_zh"`
	Repo          string `json:"repo"`
}

func main() {
	data, err := os.ReadFile("registry.json")
	if err != nil {
		fail(err.Error())
	}
	var doc struct {
		Plugins []entry `json:"plugins"`
	}
	if err := json.Unmarshal(data, &doc); err != nil {
		fail("invalid JSON: " + err.Error())
	}
	idRe := regexp.MustCompile(`^[a-z0-9][a-z0-9-]*$`)
	repoRe := regexp.MustCompile(`^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$`)
	seen := map[string]bool{}
	for i, p := range doc.Plugins {
		if p.ID == "" || p.Name == "" || p.NameZH == "" || p.Author == "" || p.Description == "" || p.DescriptionZH == "" || p.Repo == "" {
			fail(fmt.Sprintf("plugins[%d]: all fields (id, name, name_zh, author, description, description_zh, repo) are required", i))
		}
		if !idRe.MatchString(p.ID) {
			fail(p.ID + ": invalid id format")
		}
		if seen[p.ID] {
			fail(p.ID + ": duplicate id")
		}
		seen[p.ID] = true
		if !repoRe.MatchString(p.Repo) {
			fail(p.ID + ": repo must be in owner/name form")
		}
	}
	fmt.Printf("OK: %d plugins validated\n", len(doc.Plugins))
}

func fail(msg string) {
	fmt.Fprintln(os.Stderr, "verify failed: "+msg)
	os.Exit(1)
}
