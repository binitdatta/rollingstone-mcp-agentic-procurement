package com.rollingstone.platform.employee;

import com.rollingstone.platform.core.ApiResponse;
import com.rollingstone.platform.web.CorrelationFilter;
import jakarta.servlet.http.HttpServletRequest;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/v1/ai-employees")
public class EmployeeController {
    private final EmployeeService service;
    public EmployeeController(EmployeeService service) { this.service=service; }
    @GetMapping
    public ApiResponse<?> employees(@RequestParam(defaultValue="0") int page,@RequestParam(defaultValue="20") int size,HttpServletRequest req) {
        return ApiResponse.ok(service.list(EmployeeQuery.EMPLOYEES,null,page,size),CorrelationFilter.id(req));
    }
    @GetMapping("/{code}")
    public ApiResponse<?> profile(@PathVariable String code,HttpServletRequest req) {
        return ApiResponse.ok(service.profile(code),CorrelationFilter.id(req));
    }
    @GetMapping("/{code}/execution-limits")
    public ApiResponse<?> limits(@PathVariable String code,HttpServletRequest req) {
        return ApiResponse.ok(service.limits(code),CorrelationFilter.id(req));
    }
    @GetMapping("/{code}/responsibilities")
    public ApiResponse<?> responsibilities(@PathVariable String code,@RequestParam(defaultValue="0") int page,@RequestParam(defaultValue="20") int size,HttpServletRequest req) {
        return ApiResponse.ok(service.list(EmployeeQuery.RESPONSIBILITIES,code,page,size),CorrelationFilter.id(req));
    }
    @GetMapping("/{code}/schedules")
    public ApiResponse<?> schedules(@PathVariable String code,@RequestParam(defaultValue="0") int page,@RequestParam(defaultValue="20") int size,HttpServletRequest req) {
        return ApiResponse.ok(service.list(EmployeeQuery.SCHEDULES,code,page,size),CorrelationFilter.id(req));
    }
    @GetMapping("/{code}/authority-policies")
    public ApiResponse<?> policies(@PathVariable String code,@RequestParam(defaultValue="0") int page,@RequestParam(defaultValue="20") int size,HttpServletRequest req) {
        return ApiResponse.ok(service.list(EmployeeQuery.POLICIES,code,page,size),CorrelationFilter.id(req));
    }
    @GetMapping("/{code}/executions")
    public ApiResponse<?> executions(@PathVariable String code,@RequestParam(defaultValue="0") int page,@RequestParam(defaultValue="20") int size,HttpServletRequest req) {
        return ApiResponse.ok(service.list(EmployeeQuery.EXECUTIONS,code,page,size),CorrelationFilter.id(req));
    }
}
