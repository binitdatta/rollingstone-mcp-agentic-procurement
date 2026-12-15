import com.rollingstone.platform.procurement.transaction.AuthorityRules;
import static com.rollingstone.platform.procurement.transaction.AuthorityRules.*;
import java.math.BigDecimal;

public class AuthorityRulesCheck {
    static int checks=0;
    static BigDecimal d(String s){return new BigDecimal(s);}
    static Tier t(long q,String a){return new Tier(q,d(a));}
    static Policy policy(boolean exec){return new Policy("USD","EA",t(100,"2500.00"),t(500,"10000.00"),t(2000,"50000.00"),exec);}
    static Result eval(long q,String a,long prior,String money,Risk risk){return evaluate(policy(true),"USD","EA",q,d(a),prior,d(money),risk);}
    static void check(boolean b,String name){if(!b)throw new AssertionError(name); checks++; System.out.println("PASS: "+name);}
    static void denied(Runnable r,String name){boolean b=false;try{r.run();}catch(IllegalArgumentException|ArithmeticException e){b=true;}check(b,name);}
    public static void main(String[] args){
        check(eval(100,"2500.00",0,"0.00",Risk.CLEAR).decision()==Decision.AUTONOMOUS_ELIGIBLE,"Inclusive autonomous boundary");
        check(eval(101,"1.00",0,"0.00",Risk.CLEAR).rank()==1,"Quantity escalation");
        check(eval(1,"2500.01",0,"0.00",Risk.CLEAR).rank()==1,"Amount escalation by one cent");
        check(eval(500,"10000.00",0,"0.00",Risk.CLEAR).rank()==1,"Inclusive manager boundary");
        check(eval(501,"1.00",0,"0.00",Risk.CLEAR).rank()==2,"Quantity director threshold");
        check(eval(1,"10000.01",0,"0.00",Risk.CLEAR).rank()==2,"Amount director threshold");
        check(eval(2000,"50000.00",0,"0.00",Risk.CLEAR).rank()==2,"Inclusive director boundary");
        check(eval(2001,"1.00",0,"0.00",Risk.CLEAR).rank()==3,"Quantity executive threshold");
        check(eval(1,"50000.01",0,"0.00",Risk.CLEAR).rank()==3,"Amount executive threshold");
        check(eval(356,"3866.16",0,"0.00",Risk.REVIEW).rank()==1,"Step 108 vest scenario requires manager");
        check(eval(60,"600.00",60,"600.00",Risk.CLEAR).rank()==1,"Split quantity escalates");
        check(eval(10,"1300.00",10,"1300.00",Risk.CLEAR).rank()==1,"Split amount escalates");
        check(eval(10,"100.00",0,"0.00",Risk.REVIEW).rank()==1,"Missing review escalates to manager");
        check(eval(10,"100.00",0,"0.00",Risk.HIGH).rank()==2,"High risk escalates to director");
        check(eval(10,"100.00",0,"0.00",Risk.BLOCK).decision()==Decision.BLOCK,"Blocked risk denies");
        check(evaluate(policy(false),"USD","EA",2001,d("100.00"),0,d("0.00"),Risk.CLEAR).decision()==Decision.BLOCK,"Executive disabled denies");
        check(requiredRole(eval(10,"100.00",0,"0.00",Risk.CLEAR),"procurement.director.approve").equals("procurement.director.approve"),"Existing higher role never downgraded");
        check(requiredRole(eval(101,"100.00",0,"0.00",Risk.CLEAR),"procurement.approve").equals("procurement.manager.approve"),"DOA role escalation preserved");
        denied(()->requiredRole(eval(10,"100.00",0,"0.00",Risk.CLEAR),"unknown"),"Unknown existing approval role denied");
        denied(()->evaluate(policy(true),"EUR","EA",1,d("1.00"),0,d("0.00"),Risk.CLEAR),"Currency mismatch denied");
        denied(()->evaluate(policy(true),"USD","BOX",1,d("1.00"),0,d("0.00"),Risk.CLEAR),"UOM mismatch denied");
        denied(()->eval(0,"1.00",0,"0.00",Risk.CLEAR),"Zero quantity denied");
        denied(()->eval(1,"0.00",0,"0.00",Risk.CLEAR),"Zero amount denied");
        denied(()->eval(1,"0.001",0,"0.00",Risk.CLEAR),"Excess monetary precision denied");
        denied(()->eval(1,"1.00",-1,"0.00",Risk.CLEAR),"Negative exposure denied");
        denied(()->eval(Long.MAX_VALUE,"1.00",1,"0.00",Risk.CLEAR),"Quantity overflow denied");
        denied(()->new Policy("USD","EA",t(100,"2500"),t(99,"10000"),t(2000,"50000"),true),"Nonmonotonic policy denied");
        denied(()->new Policy("USD","EA",t(100,"2500"),t(500,"2500"),t(2000,"50000"),true),"Equal monetary thresholds denied");
        denied(()->eval(1,"1.00",0,"0.00",null),"Missing risk classification denied in pure engine");
        System.out.println("PASS: "+checks+" deterministic DOA checks");
    }
}
