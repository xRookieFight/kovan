package main

import (
	"context"
	"os"

	"github.com/redis/go-redis/v9"
)

func main() {
	port := os.Getenv("KOVAN_PORT")
	if port == "" {
		port = "6379"
	}
	client := redis.NewClient(&redis.Options{Addr: "127.0.0.1:" + port, Protocol: 2})
	defer client.Close()
	ctx := context.Background()
	if err := client.Set(ctx, "go", "works", 0).Err(); err != nil {
		panic(err)
	}
	if value, err := client.Get(ctx, "go").Result(); err != nil || value != "works" {
		panic("GET failed")
	}
}
