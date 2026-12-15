import com.rollingstone.platform.procurement.transaction.AuthorityRules;
import com.rollingstone.platform.procurement.transaction.IssuanceRules;

public class IssuanceRulesCheck {
    private static final AuthorityRules.Decision ELIGIBLE=AuthorityRules.Decision.AUTONOMOUS_ELIGIBLE;
    private static void check(boolean condition,String label) {if(!condition) throw new AssertionError(label);System.out.println("PASS: "+label);}
    public static void main(String[] args) {
        check(IssuanceRules.autonomous(true,true,ELIGIBLE,"procurement.approve",1,1),"Explicit grant permits lowest-role single-quorum delegated issuance");
        check(!IssuanceRules.autonomous(false,true,ELIGIBLE,"procurement.approve",1,1),"Issuance disabled by default");
        check(!IssuanceRules.autonomous(true,false,ELIGIBLE,"procurement.approve",1,1),"Approval infrastructure must be enabled");
        check(!IssuanceRules.autonomous(true,true,ELIGIBLE,"procurement.approve",1,0),"Missing or expired grant denied");
        check(!IssuanceRules.autonomous(true,true,ELIGIBLE,"procurement.approve",1,2),"Ambiguous grant denied");
        check(!IssuanceRules.autonomous(true,true,ELIGIBLE,"procurement.approve",2,1),"Higher approval quorum cannot be bypassed");
        check(!IssuanceRules.autonomous(true,true,ELIGIBLE,"procurement.manager.approve",1,1),"Higher approval role cannot be bypassed");
        check(!IssuanceRules.autonomous(true,true,AuthorityRules.Decision.HUMAN_APPROVAL,"procurement.approve",1,1),"Human review cannot be bypassed");
        check(!IssuanceRules.autonomous(true,true,AuthorityRules.Decision.BLOCK,"procurement.approve",1,1),"Blocked authority cannot issue");
        check(!IssuanceRules.autonomous(true,true,null,"procurement.approve",1,1),"Missing authority evidence cannot issue");
        check(!IssuanceRules.autonomous(true,true,ELIGIBLE,null,1,1),"Missing approval role cannot issue");
        check(!IssuanceRules.autonomous(true,true,ELIGIBLE,"procurement.approve",0,1),"Invalid quorum cannot issue");
        System.out.println("PASS: 12 deterministic issuance checks");
    }
}
