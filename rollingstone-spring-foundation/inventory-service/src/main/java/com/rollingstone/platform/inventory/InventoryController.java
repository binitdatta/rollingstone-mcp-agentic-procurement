package com.rollingstone.platform.inventory;
import java.time.LocalDate;
import com.rollingstone.platform.core.ApiResponse;
import com.rollingstone.platform.web.CorrelationFilter;
import jakarta.servlet.http.HttpServletRequest;
import org.springframework.format.annotation.DateTimeFormat;
import org.springframework.web.bind.annotation.*;
@RestController
@RequestMapping("/api/v1")
public class InventoryController {
    private final InventoryService service;
    public InventoryController(InventoryService service) { this.service=service; }
    @GetMapping("/products")
    public ApiResponse<InventoryRepository.PageDto> products(
            @RequestParam(name="warehouseCode",required=false) String warehouseCode,
            @RequestParam(name="productSku",required=false) String productSku,
            @RequestParam(name="from",required=false) @DateTimeFormat(iso=DateTimeFormat.ISO.DATE) LocalDate from,
            @RequestParam(name="to",required=false) @DateTimeFormat(iso=DateTimeFormat.ISO.DATE) LocalDate to,
            @RequestParam(name="page",defaultValue="0") int page,
            @RequestParam(name="size",defaultValue="20") int size,
            HttpServletRequest req) {
        return ApiResponse.ok(service.list(InventoryQuery.PRODUCTS,warehouseCode,productSku,from,to,page,size),CorrelationFilter.id(req));
    }

    @GetMapping("/warehouses")
    public ApiResponse<InventoryRepository.PageDto> warehouses(
            @RequestParam(name="warehouseCode",required=false) String warehouseCode,
            @RequestParam(name="productSku",required=false) String productSku,
            @RequestParam(name="from",required=false) @DateTimeFormat(iso=DateTimeFormat.ISO.DATE) LocalDate from,
            @RequestParam(name="to",required=false) @DateTimeFormat(iso=DateTimeFormat.ISO.DATE) LocalDate to,
            @RequestParam(name="page",defaultValue="0") int page,
            @RequestParam(name="size",defaultValue="20") int size,
            HttpServletRequest req) {
        return ApiResponse.ok(service.list(InventoryQuery.WAREHOUSES,warehouseCode,productSku,from,to,page,size),CorrelationFilter.id(req));
    }

    @GetMapping("/inventory/balances")
    public ApiResponse<InventoryRepository.PageDto> balances(
            @RequestParam(name="warehouseCode",required=false) String warehouseCode,
            @RequestParam(name="productSku",required=false) String productSku,
            @RequestParam(name="from",required=false) @DateTimeFormat(iso=DateTimeFormat.ISO.DATE) LocalDate from,
            @RequestParam(name="to",required=false) @DateTimeFormat(iso=DateTimeFormat.ISO.DATE) LocalDate to,
            @RequestParam(name="page",defaultValue="0") int page,
            @RequestParam(name="size",defaultValue="20") int size,
            HttpServletRequest req) {
        return ApiResponse.ok(service.list(InventoryQuery.BALANCES,warehouseCode,productSku,from,to,page,size),CorrelationFilter.id(req));
    }

    @GetMapping("/inventory/availability")
    public ApiResponse<InventoryRepository.PageDto> availability(
            @RequestParam(name="warehouseCode",required=false) String warehouseCode,
            @RequestParam(name="productSku",required=false) String productSku,
            @RequestParam(name="from",required=false) @DateTimeFormat(iso=DateTimeFormat.ISO.DATE) LocalDate from,
            @RequestParam(name="to",required=false) @DateTimeFormat(iso=DateTimeFormat.ISO.DATE) LocalDate to,
            @RequestParam(name="page",defaultValue="0") int page,
            @RequestParam(name="size",defaultValue="20") int size,
            HttpServletRequest req) {
        return ApiResponse.ok(service.list(InventoryQuery.AVAILABILITY,warehouseCode,productSku,from,to,page,size),CorrelationFilter.id(req));
    }

    @GetMapping("/inventory/reservations")
    public ApiResponse<InventoryRepository.PageDto> reservations(
            @RequestParam(name="warehouseCode",required=false) String warehouseCode,
            @RequestParam(name="productSku",required=false) String productSku,
            @RequestParam(name="from",required=false) @DateTimeFormat(iso=DateTimeFormat.ISO.DATE) LocalDate from,
            @RequestParam(name="to",required=false) @DateTimeFormat(iso=DateTimeFormat.ISO.DATE) LocalDate to,
            @RequestParam(name="page",defaultValue="0") int page,
            @RequestParam(name="size",defaultValue="20") int size,
            HttpServletRequest req) {
        return ApiResponse.ok(service.list(InventoryQuery.RESERVATIONS,warehouseCode,productSku,from,to,page,size),CorrelationFilter.id(req));
    }

    @GetMapping("/inventory/transactions")
    public ApiResponse<InventoryRepository.PageDto> transactions(
            @RequestParam(name="warehouseCode",required=false) String warehouseCode,
            @RequestParam(name="productSku",required=false) String productSku,
            @RequestParam(name="from",required=false) @DateTimeFormat(iso=DateTimeFormat.ISO.DATE) LocalDate from,
            @RequestParam(name="to",required=false) @DateTimeFormat(iso=DateTimeFormat.ISO.DATE) LocalDate to,
            @RequestParam(name="page",defaultValue="0") int page,
            @RequestParam(name="size",defaultValue="20") int size,
            HttpServletRequest req) {
        return ApiResponse.ok(service.list(InventoryQuery.TRANSACTIONS,warehouseCode,productSku,from,to,page,size),CorrelationFilter.id(req));
    }

    @GetMapping("/inventory/demand")
    public ApiResponse<InventoryRepository.PageDto> demand(
            @RequestParam(name="warehouseCode",required=false) String warehouseCode,
            @RequestParam(name="productSku",required=false) String productSku,
            @RequestParam(name="from",required=false) @DateTimeFormat(iso=DateTimeFormat.ISO.DATE) LocalDate from,
            @RequestParam(name="to",required=false) @DateTimeFormat(iso=DateTimeFormat.ISO.DATE) LocalDate to,
            @RequestParam(name="page",defaultValue="0") int page,
            @RequestParam(name="size",defaultValue="20") int size,
            HttpServletRequest req) {
        return ApiResponse.ok(service.list(InventoryQuery.DEMAND,warehouseCode,productSku,from,to,page,size),CorrelationFilter.id(req));
    }

    @GetMapping("/inventory/demand-summary")
    public ApiResponse<InventoryRepository.PageDto> demand_summary(
            @RequestParam(name="warehouseCode",required=false) String warehouseCode,
            @RequestParam(name="productSku",required=false) String productSku,
            @RequestParam(name="from",required=false) @DateTimeFormat(iso=DateTimeFormat.ISO.DATE) LocalDate from,
            @RequestParam(name="to",required=false) @DateTimeFormat(iso=DateTimeFormat.ISO.DATE) LocalDate to,
            @RequestParam(name="page",defaultValue="0") int page,
            @RequestParam(name="size",defaultValue="20") int size,
            HttpServletRequest req) {
        return ApiResponse.ok(service.list(InventoryQuery.DEMAND_SUMMARY,warehouseCode,productSku,from,to,page,size),CorrelationFilter.id(req));
    }

    @GetMapping("/inventory/replenishment-policies")
    public ApiResponse<InventoryRepository.PageDto> policies(
            @RequestParam(name="warehouseCode",required=false) String warehouseCode,
            @RequestParam(name="productSku",required=false) String productSku,
            @RequestParam(name="from",required=false) @DateTimeFormat(iso=DateTimeFormat.ISO.DATE) LocalDate from,
            @RequestParam(name="to",required=false) @DateTimeFormat(iso=DateTimeFormat.ISO.DATE) LocalDate to,
            @RequestParam(name="page",defaultValue="0") int page,
            @RequestParam(name="size",defaultValue="20") int size,
            HttpServletRequest req) {
        return ApiResponse.ok(service.list(InventoryQuery.POLICIES,warehouseCode,productSku,from,to,page,size),CorrelationFilter.id(req));
    }

    @GetMapping("/inventory/replenishment-candidates")
    public ApiResponse<InventoryRepository.PageDto> candidates(
            @RequestParam(name="warehouseCode",required=false) String warehouseCode,
            @RequestParam(name="productSku",required=false) String productSku,
            @RequestParam(name="from",required=false) @DateTimeFormat(iso=DateTimeFormat.ISO.DATE) LocalDate from,
            @RequestParam(name="to",required=false) @DateTimeFormat(iso=DateTimeFormat.ISO.DATE) LocalDate to,
            @RequestParam(name="page",defaultValue="0") int page,
            @RequestParam(name="size",defaultValue="20") int size,
            HttpServletRequest req) {
        return ApiResponse.ok(service.list(InventoryQuery.CANDIDATES,warehouseCode,productSku,from,to,page,size),CorrelationFilter.id(req));
    }
}
