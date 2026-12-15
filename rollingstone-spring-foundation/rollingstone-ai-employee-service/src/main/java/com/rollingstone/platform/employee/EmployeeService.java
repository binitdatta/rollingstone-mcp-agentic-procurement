package com.rollingstone.platform.employee;

import java.util.Map;
import com.rollingstone.platform.core.BusinessException;
import com.rollingstone.platform.observability.AuditLogger;
import com.rollingstone.platform.security.CurrentActor;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
@Transactional(readOnly=true)
@PreAuthorize("hasAuthority('ROLE_ai-employee.read')")
public class EmployeeService {
    private final EmployeeRepository repository;
    public EmployeeService(EmployeeRepository repository) { this.repository=repository; }
    public EmployeeRepository.PageDto list(EmployeeQuery query,String code,int page,int size) {
        validate(code,page,size);
        if(code!=null && !repository.exists(code)) throw new BusinessException(BusinessException.Kind.NOT_FOUND,"AI employee not found");
        var result=repository.list(query,code,page,size);
        AuditLogger.event("ai-employee."+query.name().toLowerCase(java.util.Locale.ROOT),CurrentActor.subject(),code==null?"ALL":code,"SUCCESS");
        return result;
    }
    public Map<String,Object> profile(String code) { return list(EmployeeQuery.EMPLOYEES,code,0,1).items().getFirst(); }
    public Map<String,Object> limits(String code) {
        var items=list(EmployeeQuery.LIMITS,code,0,1).items();
        if(items.isEmpty()) throw new BusinessException(BusinessException.Kind.NOT_FOUND,"Execution limits not configured");
        return items.getFirst();
    }
    private static void validate(String code,int page,int size) {
        if(page<0 || page>10000 || size<1 || size>100) throw new BusinessException(BusinessException.Kind.INVALID,"Invalid page or size");
        if(code!=null && !code.matches("[A-Za-z0-9_-]{1,40}")) throw new BusinessException(BusinessException.Kind.INVALID,"Invalid employee code");
    }
}
