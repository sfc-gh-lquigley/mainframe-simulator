FROM golang:1.21-alpine AS builder

WORKDIR /app

COPY go.mod ./
RUN go mod download

COPY main.go ./
RUN go build -o compliance-service main.go

FROM alpine:latest

WORKDIR /app

COPY --from=builder /app/compliance-service .

EXPOSE 8003

CMD ["./compliance-service"]
