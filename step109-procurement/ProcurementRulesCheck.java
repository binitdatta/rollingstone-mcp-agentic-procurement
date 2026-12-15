import com.rollingstone.platform.procurement.transaction.ProcurementRules;
import java.math.BigDecimal;
import java.time.LocalDate;
public class ProcurementRulesCheck {
    private static int passed=0;
    static void check(boolean valid,String label) {if(!valid)throw new AssertionError(label);passed++;System.out.println("PASS: "+label);}
    static void rejects(Runnable r,String label) {try{r.run();}catch(IllegalArgumentException expected){check(true,label);return;}throw new AssertionError(label);}
    public static void main(String[] args) {
        var d=LocalDate.of(2026,12,15);
        check(ProcurementRules.amount(356,new BigDecimal("10.86")).equals(new BigDecimal("3866.16")),"exact merchandise amount");
        check(ProcurementRules.amount(1,new BigDecimal("1.0050")).equals(new BigDecimal("1.01")),"half-up matches MySQL DECIMAL rounding");
        check(ProcurementRules.amount(3,new BigDecimal("0.3333")).equals(new BigDecimal("1.00")),"four-decimal unit price");
        rejects(()->ProcurementRules.amount(0,BigDecimal.ONE),"zero quantity denied");
        rejects(()->ProcurementRules.amount(1,BigDecimal.ZERO),"zero unit price denied");
        rejects(()->ProcurementRules.amount(1,new BigDecimal("1.00001")),"excess price scale denied");
        rejects(()->ProcurementRules.amount(1_000_000,new BigDecimal("999999999999.9999")),"overflow denied");
        rejects(()->ProcurementRules.amount(1,new BigDecimal("0.0001")),"zero rounded amount denied");
        ProcurementRules.quantity(100,10,10,100);check(true,"inclusive offer maximum");
        rejects(()->ProcurementRules.quantity(9,10,1,100),"minimum quantity enforced");
        rejects(()->ProcurementRules.quantity(11,10,10,100),"multiple enforced");
        rejects(()->ProcurementRules.quantity(101,10,1,100),"maximum enforced");
        rejects(()->ProcurementRules.quantity(10,1,0,100),"invalid multiple denied");
        ProcurementRules.delivery(d,d.plusDays(5),d,d.plusDays(10),5);check(true,"valid lead time");
        rejects(()->ProcurementRules.delivery(d,d.plusDays(4),d,d.plusDays(10),5),"insufficient lead time denied");
        rejects(()->ProcurementRules.delivery(d,d.plusDays(5),d.minusDays(10),d.minusDays(1),0),"expired offer denied");
        rejects(()->ProcurementRules.delivery(d,d.plusDays(11),d,d.plusDays(10),0),"delivery beyond validity denied");
        rejects(()->ProcurementRules.delivery(d,d.plusDays(2),d.plusDays(1),d.plusDays(10),0),"future offer denied");
        ProcurementRules.sufficient(new BigDecimal("100.00"),new BigDecimal("100.00"));check(true,"exact budget sufficient");
        rejects(()->ProcurementRules.sufficient(new BigDecimal("99.99"),new BigDecimal("100.00")),"budget shortfall denied");
        rejects(()->ProcurementRules.code("invalid key!",100),"invalid idempotency key denied");
        rejects(()->ProcurementRules.text("line\nbreak",1000),"control characters denied");
        check(ProcurementRules.text(" normal ",100).equals("normal"),"normalized text");
        System.out.println("PASS: "+passed+" deterministic Java rule checks");
    }
}
