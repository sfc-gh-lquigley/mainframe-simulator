package main

import (
	"context"
	"encoding/json"
	"fmt"
	"log"
	"math/rand"
	"net/http"
	"os"
	"time"

	"go.opentelemetry.io/contrib/instrumentation/net/http/otelhttp"
	"go.opentelemetry.io/otel"
	"go.opentelemetry.io/otel/attribute"
	"go.opentelemetry.io/otel/codes"
	"go.opentelemetry.io/otel/exporters/otlp/otlptrace/otlptracehttp"
	"go.opentelemetry.io/otel/propagation"
	"go.opentelemetry.io/otel/sdk/resource"
	sdktrace "go.opentelemetry.io/otel/sdk/trace"
	semconv "go.opentelemetry.io/otel/semconv/v1.21.0"
	"go.opentelemetry.io/otel/trace"
)

const (
	serviceName      = "compliance-service"
	serviceNamespace = "wire-transfer"
)

var (
	tracer             trace.Tracer
	ofacMatchRate      float64
	complianceLatencyMin int
	complianceLatencyMax int
)

type ComplianceRequest struct {
	WireTransferID   string `json:"wire_transfer_id"`
	CustomerID       string `json:"customer_id"`
	BeneficiaryName  string `json:"beneficiary_name"`
	DestinationBank  string `json:"destination_bank"`
}

type ComplianceResponse struct {
	Status           string `json:"status"`
	Message          string `json:"message"`
	WireTransferID   string `json:"wire_transfer_id"`
	ScreeningLatencyMs int  `json:"screening_latency_ms,omitempty"`
	Reason           string `json:"reason,omitempty"`
}

func init() {
	rand.Seed(time.Now().UnixNano())
	
	// Configuration from environment
	ofacMatchRate = getEnvFloat("OFAC_MATCH_RATE", 0.03) // 3%
	complianceLatencyMin = getEnvInt("COMPLIANCE_LATENCY_MIN_MS", 100)
	complianceLatencyMax = getEnvInt("COMPLIANCE_LATENCY_MAX_MS", 300)
}

func getEnvFloat(key string, defaultValue float64) float64 {
	val := os.Getenv(key)
	if val == "" {
		return defaultValue
	}
	var result float64
	fmt.Sscanf(val, "%f", &result)
	return result
}

func getEnvInt(key string, defaultValue int) int {
	val := os.Getenv(key)
	if val == "" {
		return defaultValue
	}
	var result int
	fmt.Sscanf(val, "%d", &result)
	return result
}

func initTracer() func() {
	ctx := context.Background()
	
	otelEndpoint := os.Getenv("OTEL_EXPORTER_OTLP_ENDPOINT")
	if otelEndpoint == "" {
		otelEndpoint = "http://localhost:4318"
	}
	
	deploymentEnv := os.Getenv("DEPLOYMENT_ENVIRONMENT")
	if deploymentEnv == "" {
		deploymentEnv = "wellsfargo-demo-prod"
	}
	
	// Create resource
	res, err := resource.New(ctx,
		resource.WithAttributes(
			semconv.ServiceName(serviceName),
			semconv.ServiceNamespace(serviceNamespace),
			semconv.DeploymentEnvironment(deploymentEnv),
			semconv.ServiceVersion("1.0.0"),
		),
	)
	if err != nil {
		log.Fatalf("Failed to create resource: %v", err)
	}
	
	// Create OTLP HTTP exporter
	exporter, err := otlptracehttp.New(ctx,
		otlptracehttp.WithEndpoint(otelEndpoint+"/v1/traces"),
		otlptracehttp.WithInsecure(),
	)
	if err != nil {
		log.Fatalf("Failed to create OTLP exporter: %v", err)
	}
	
	// Create tracer provider
	tp := sdktrace.NewTracerProvider(
		sdktrace.WithBatcher(exporter),
		sdktrace.WithResource(res),
	)
	
	otel.SetTracerProvider(tp)
	otel.SetTextMapPropagator(propagation.NewCompositeTextMapPropagator(
		propagation.TraceContext{},
		propagation.Baggage{},
	))
	
	tracer = tp.Tracer(serviceName)
	
	return func() {
		if err := tp.Shutdown(ctx); err != nil {
			log.Printf("Error shutting down tracer provider: %v", err)
		}
	}
}

func simulateLatency() int {
	latencyMs := complianceLatencyMin + rand.Intn(complianceLatencyMax-complianceLatencyMin+1)
	time.Sleep(time.Duration(latencyMs) * time.Millisecond)
	return latencyMs
}

func healthHandler(w http.ResponseWriter, r *http.Request) {
	w.Header().Set("Content-Type", "application/json")
	json.NewEncoder(w).Encode(map[string]string{
		"status":  "healthy",
		"service": serviceName,
	})
}

func complianceScreenHandler(w http.ResponseWriter, r *http.Request) {
	ctx := r.Context()
	span := trace.SpanFromContext(ctx)
	
	var req ComplianceRequest
	if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
		http.Error(w, "Invalid request", http.StatusBadRequest)
		return
	}
	
	// Add span attributes
	span.SetAttributes(
		attribute.String("wire.transfer_id", req.WireTransferID),
		attribute.String("customer.id", req.CustomerID),
		attribute.String("beneficiary.name", req.BeneficiaryName),
	)
	
	log.Printf("Compliance screening started: wire_transfer_id=%s customer_id=%s",
		req.WireTransferID, req.CustomerID)
	
	// Simulate screening latency
	latencyMs := simulateLatency()
	
	// Simulate OFAC match
	ofacMatch := rand.Float64() < ofacMatchRate
	
	var resp ComplianceResponse
	resp.WireTransferID = req.WireTransferID
	resp.ScreeningLatencyMs = latencyMs
	
	if ofacMatch {
		resp.Status = "HOLD"
		resp.Message = "Compliance review required"
		resp.Reason = "OFAC sanctions match"
		
		span.SetAttributes(
			attribute.String("compliance.status", "hold"),
			attribute.String("compliance.reason", "ofac_match"),
		)
		span.SetStatus(codes.Ok, "OFAC match - hold required")
		
		log.Printf("OFAC match detected: wire_transfer_id=%s beneficiary=%s",
			req.WireTransferID, req.BeneficiaryName)
	} else {
		resp.Status = "CLEAR"
		resp.Message = "Compliance screening passed"
		
		span.SetAttributes(
			attribute.String("compliance.status", "clear"),
		)
		span.SetStatus(codes.Ok, "Compliance clear")
		
		log.Printf("Compliance screening passed: wire_transfer_id=%s latency_ms=%d",
			req.WireTransferID, latencyMs)
	}
	
	w.Header().Set("Content-Type", "application/json")
	json.NewEncoder(w).Encode(resp)
}

func main() {
	shutdown := initTracer()
	defer shutdown()
	
	log.Printf("Starting %s on port 8003", serviceName)
	
	mux := http.NewServeMux()
	mux.HandleFunc("/health", healthHandler)
	mux.HandleFunc("/compliance/screen", complianceScreenHandler)
	
	// Wrap with OTel instrumentation
	handler := otelhttp.NewHandler(mux, serviceName)
	
	if err := http.ListenAndServe(":8003", handler); err != nil {
		log.Fatalf("Server failed: %v", err)
	}
}
