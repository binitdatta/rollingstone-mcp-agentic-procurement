package com.rollingstone.platform.receiving;
import java.util.Map;
import org.junit.jupiter.api.Test;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.namedparam.NamedParameterJdbcTemplate;
import org.springframework.jdbc.datasource.embedded.EmbeddedDatabaseBuilder;
import org.springframework.jdbc.datasource.embedded.EmbeddedDatabaseType;
import static org.junit.jupiter.api.Assertions.*;
class ReceivingRepositoryTest {
 @Test void outstandingAggregationAndFiltering(){
   var db=new EmbeddedDatabaseBuilder().generateUniqueName(true).setType(EmbeddedDatabaseType.H2).build();
   try {
    var jdbc=new JdbcTemplate(db);
    jdbc.execute("CREATE TABLE v_inbound_shipment_lines (warehouse_code VARCHAR(30),product_sku VARCHAR(40),shipment_number VARCHAR(40),outstanding_qty INT,status VARCHAR(30),expected_arrival DATE)");
    jdbc.execute("INSERT INTO v_inbound_shipment_lines VALUES ('W1','P1','SH1',10,'EXPECTED',CURRENT_DATE+1),('W1','P1','SH2',5,'IN_TRANSIT',CURRENT_DATE-1),('W2','P1','SH3',8,'EXPECTED',CURRENT_DATE+1)");
    var repo=new ReceivingRepository(new NamedParameterJdbcTemplate(db));
    var result=repo.list(ReceivingQuery.OUTSTANDING,Map.of("warehouse_code","W1"),0,20);
    assertEquals(1,result.totalElements());
    assertEquals(15,((Number)result.items().getFirst().get("outstandingQty")).intValue());
    assertEquals(5,((Number)result.items().getFirst().get("overdueQty")).intValue());
    assertEquals(0,repo.list(ReceivingQuery.OUTSTANDING,Map.of("warehouse_code","W1' OR '1'='1"),0,20).totalElements());
   } finally {db.shutdown();}
 }
}
