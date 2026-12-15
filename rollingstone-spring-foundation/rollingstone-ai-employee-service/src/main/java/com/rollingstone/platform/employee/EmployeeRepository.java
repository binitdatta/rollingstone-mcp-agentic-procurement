package com.rollingstone.platform.employee;

import java.util.*;
import org.springframework.jdbc.core.namedparam.NamedParameterJdbcTemplate;
import org.springframework.jdbc.core.namedparam.MapSqlParameterSource;
import org.springframework.stereotype.Repository;

@Repository
public class EmployeeRepository {
    private final NamedParameterJdbcTemplate jdbc;
    public EmployeeRepository(NamedParameterJdbcTemplate jdbc) { this.jdbc=jdbc; }
    public record PageDto(List<Map<String,Object>> items,int page,int size,long totalElements,long totalPages) {}
    public boolean exists(String code) {
        return Objects.requireNonNull(jdbc.queryForObject("SELECT COUNT(*) FROM ai_employee WHERE employee_code=:code", Map.of("code",code),Long.class))>0;
    }
    public PageDto list(EmployeeQuery query,String code,int page,int size) {
        String sql=" FROM ("+query.sql+(code==null?"":" WHERE e.employee_code=:code")+") q";
        var params=new MapSqlParameterSource();
        if(code!=null) params.addValue("code",code);
        long count=Objects.requireNonNull(jdbc.queryForObject("SELECT COUNT(*)"+sql,params,Long.class));
        params.addValue("limit",size).addValue("offset",(long)page*size);
        var items=jdbc.query("SELECT *"+sql+" ORDER BY "+query.order+" LIMIT :limit OFFSET :offset",params,(rs,row)->{
            Map<String,Object> item=new LinkedHashMap<>();
            var meta=rs.getMetaData();
            for(int i=1;i<=meta.getColumnCount();i++) {
                Object value=rs.getObject(i);
                if(value instanceof java.sql.Timestamp t) value=t.toLocalDateTime();
                item.put(camel(meta.getColumnLabel(i)),value);
            }
            return item;
        });
        return new PageDto(items,page,size,count,count/size+(count%size==0?0:1));
    }
    static String camel(String label) {
        String[] parts=label.toLowerCase(Locale.ROOT).split("_");
        StringBuilder result=new StringBuilder(parts[0]);
        for(int i=1;i<parts.length;i++) if(!parts[i].isEmpty()) result.append(Character.toUpperCase(parts[i].charAt(0))).append(parts[i].substring(1));
        return result.toString();
    }
}
