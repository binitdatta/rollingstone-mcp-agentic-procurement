package com.rollingstone.platform.web;

import com.rollingstone.platform.core.BusinessException;
import jakarta.servlet.http.HttpServletRequest;
import org.springframework.http.*; import org.springframework.web.bind.annotation.*;
import org.springframework.web.bind.MethodArgumentNotValidException;
import org.springframework.web.servlet.mvc.method.annotation.ResponseEntityExceptionHandler;
import org.springframework.web.context.request.WebRequest;

@RestControllerAdvice
public class ApiErrors extends ResponseEntityExceptionHandler {
 @ExceptionHandler(BusinessException.class) public ProblemDetail business(BusinessException ex,HttpServletRequest req){
  HttpStatus status=switch(ex.kind()){case NOT_FOUND->HttpStatus.NOT_FOUND;case CONFLICT->HttpStatus.CONFLICT;case INVALID->HttpStatus.BAD_REQUEST;};
  ProblemDetail p=ProblemDetail.forStatusAndDetail(status,ex.getMessage());p.setProperty("correlationId",CorrelationFilter.id(req));return p;
 }
 @Override protected ResponseEntity<Object> handleMethodArgumentNotValid(MethodArgumentNotValidException ex,HttpHeaders headers,HttpStatusCode status,WebRequest req){
  ProblemDetail p=ProblemDetail.forStatusAndDetail(status,"Request validation failed");
  p.setProperty("fields",ex.getBindingResult().getFieldErrors().stream().map(e->e.getField()).distinct().toList());
  return handleExceptionInternal(ex,p,headers,status,req);
 }
 @Override protected ResponseEntity<Object> handleExceptionInternal(Exception ex,Object body,HttpHeaders headers,HttpStatusCode status,WebRequest request){
  ProblemDetail p=body instanceof ProblemDetail pd?pd:ProblemDetail.forStatus(status);
  p.setProperty("correlationId",request.getAttribute(CorrelationFilter.HEADER,WebRequest.SCOPE_REQUEST));
  return super.handleExceptionInternal(ex,p,headers,status,request);
 }
}
