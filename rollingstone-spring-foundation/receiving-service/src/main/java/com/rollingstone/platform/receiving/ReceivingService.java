package com.rollingstone.platform.receiving;
import java.util.*;
import com.rollingstone.platform.core.BusinessException;
import com.rollingstone.platform.observability.AuditLogger;
import com.rollingstone.platform.security.CurrentActor;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
@Service @Transactional(readOnly=true)
public class ReceivingService {
    private final ReceivingRepository repository;
    public ReceivingService(ReceivingRepository repository){this.repository=repository;}
    @PreAuthorize("hasAuthority('ROLE_receiving.read')")
    public ReceivingRepository.PageDto list(ReceivingQuery query, Map<String,String> raw, int page,int size){
        if(page<0 || page>10000 || size<1 || size>100) invalid("Invalid page or size");
        var filters=new LinkedHashMap<String,String>();
        for(var entry:raw.entrySet()){
            if(Set.of("page","size").contains(entry.getKey())) continue;
            String key=entry.getKey().replaceAll("([A-Z])","_$1").toLowerCase(Locale.ROOT);
            String value=entry.getValue().strip();
            if(!query.filters.contains(key)) invalid("Unsupported filter: "+entry.getKey());
            if(value.isEmpty() || value.length()>100 || value.chars().anyMatch(Character::isISOControl)) invalid("Invalid filter value");
            filters.put(key,value);
        }
        var result=repository.list(query,filters,page,size);
        AuditLogger.event("receiving."+query.name().toLowerCase(Locale.ROOT),CurrentActor.subject(),query.name(),"SUCCESS");
        return result;
    }
    private static void invalid(String message){throw new BusinessException(BusinessException.Kind.INVALID,message);}
}
