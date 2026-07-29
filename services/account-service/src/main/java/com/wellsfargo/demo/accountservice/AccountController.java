package com.wellsfargo.demo.accountservice;

import io.opentelemetry.api.GlobalOpenTelemetry;
import io.opentelemetry.api.trace.Span;
import io.opentelemetry.api.trace.SpanKind;
import io.opentelemetry.api.trace.StatusCode;
import io.opentelemetry.api.trace.Tracer;
import io.opentelemetry.context.Scope;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.data.redis.core.RedisTemplate;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.reactive.function.client.WebClient;

import java.time.Duration;
import java.util.Map;
import java.util.Random;
import java.util.concurrent.TimeUnit;

@RestController
@RequestMapping("/accounts")
public class AccountController {
    
    private static final Logger log = LoggerFactory.getLogger(AccountController.class);
    private static final Random random = new Random();
    private static final Tracer tracer = GlobalOpenTelemetry.getTracer("account-service");
    
    @Autowired
    private RedisTemplate<String, String> redisTemplate;
    
    @Autowired
    private WebClient.Builder webClientBuilder;
    
    @Value("${mainframe.url}")
    private String mainframeUrl;
    
    @Value("${redis.cache.ttl:300}")
    private int redisCacheTtl;
    
    @Value("${insufficient.funds.rate:0.05}")
    private double insufficientFundsRate;
    
    @GetMapping("/health")
    public Map<String, String> health() {
        return Map.of("status", "healthy", "service", "account-service");
    }
    
    @PostMapping("/check-balance")
    public Map<String, Object> checkBalance(@RequestBody Map<String, Object> request) {
        String wireTransferId = (String) request.get("wire_transfer_id");
        String customerId = (String) request.get("customer_id");
        String accountNumber = (String) request.get("account_number");
        double amount = ((Number) request.get("amount")).doubleValue();
        
        Span span = Span.current();
        span.setAttribute("wire.transfer_id", wireTransferId);
        span.setAttribute("customer.id", customerId);
        span.setAttribute("account.number", accountNumber);
        span.setAttribute("requested.amount", amount);
        
        log.info("Balance check started: wire_transfer_id={} customer_id={} account={} amount={}",
                wireTransferId, customerId, accountNumber, amount);
        
        // Check Redis cache first
        String cacheKey = "balance:" + accountNumber;
        String cachedBalance = redisTemplate.opsForValue().get(cacheKey);
        
        double balance;
        boolean cacheHit = cachedBalance != null;
        
        if (cacheHit) {
            balance = Double.parseDouble(cachedBalance);
            span.setAttribute("cache.hit", true);
            log.info("Cache hit: wire_transfer_id={} account={} balance={}",
                    wireTransferId, accountNumber, balance);
        } else {
            span.setAttribute("cache.hit", false);
            log.info("Cache miss - calling mainframe: wire_transfer_id={} account={}",
                    wireTransferId, accountNumber);
            
            // Call mainframe
            Span mainframeSpan = tracer.spanBuilder("mainframe-api")
                    .setSpanKind(SpanKind.CLIENT)
                    .setAttribute("peer.service", "mainframe-api")
                    .setAttribute("db.system", "cics")
                    .setAttribute("db.name", "mainframe")
                    .setAttribute("db.operation", "query-account")
                    .setAttribute("db.statement", "CICS EXEC ACCTQRY ACCOUNT=" + accountNumber)
                    .startSpan();
            
            try (Scope scope = mainframeSpan.makeCurrent()) {
                Map<String, Object> mainframeRequest = Map.of(
                        "transaction_id", wireTransferId,
                        "customer_id", customerId,
                        "account_number", accountNumber
                );
                
                Map<String, Object> mainframeResponse = webClientBuilder.build()
                        .post()
                        .uri(mainframeUrl + "/cics/query-account")
                        .bodyValue(mainframeRequest)
                        .retrieve()
                        .bodyToMono(Map.class)
                        .block(Duration.ofSeconds(10));
                
                if ("success".equals(mainframeResponse.get("status"))) {
                    balance = ((Number) mainframeResponse.get("balance")).doubleValue();
                    
                    // Cache the balance
                    redisTemplate.opsForValue().set(cacheKey, String.valueOf(balance),
                            redisCacheTtl, TimeUnit.SECONDS);
                    
                    log.info("Mainframe query successful: wire_transfer_id={} balance={}",
                            wireTransferId, balance);
                    mainframeSpan.setStatus(StatusCode.OK);
                } else {
                    log.error("Mainframe query failed: wire_transfer_id={} error={}",
                            wireTransferId, mainframeResponse.get("message"));
                    mainframeSpan.setStatus(StatusCode.ERROR, "Mainframe query failed");
                    span.setStatus(StatusCode.ERROR, "Mainframe query failed");
                    mainframeSpan.end();
                    return Map.of(
                            "status", "error",
                            "message", "Mainframe query failed",
                            "wire_transfer_id", wireTransferId
                    );
                }
            } catch (Exception e) {
                log.error("Mainframe call exception: wire_transfer_id={} error={}",
                        wireTransferId, e.getMessage(), e);
                mainframeSpan.setStatus(StatusCode.ERROR, "Mainframe timeout");
                mainframeSpan.recordException(e);
                mainframeSpan.end();
                span.setStatus(StatusCode.ERROR, "Mainframe timeout");
                return Map.of(
                        "status", "error",
                        "message", "Mainframe timeout",
                        "wire_transfer_id", wireTransferId
                );
            } finally {
                mainframeSpan.end();
            }
        }
        
        // Check if sufficient funds (with simulated insufficient funds scenario)
        boolean insufficient = (balance < amount) || (random.nextDouble() < insufficientFundsRate);
        
        if (insufficient) {
            log.warn("Insufficient funds: wire_transfer_id={} balance={} requested={}",
                    wireTransferId, balance, amount);
            span.setAttribute("funds.status", "insufficient");
            span.setStatus(StatusCode.OK);
            return Map.of(
                    "status", "insufficient",
                    "available_balance", balance,
                    "requested_amount", amount,
                    "wire_transfer_id", wireTransferId,
                    "cache_hit", cacheHit
            );
        }
        
        log.info("Sufficient funds: wire_transfer_id={} balance={} requested={}",
                wireTransferId, balance, amount);
        span.setAttribute("funds.status", "sufficient");
        span.setStatus(StatusCode.OK);
        
        return Map.of(
                "status", "sufficient",
                "available_balance", balance,
                "requested_amount", amount,
                "wire_transfer_id", wireTransferId,
                "cache_hit", cacheHit
        );
    }
}
