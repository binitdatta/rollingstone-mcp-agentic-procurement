import com.rollingstone.platform.procurement.transaction.ApprovalRules;
import static com.rollingstone.platform.procurement.transaction.ApprovalRules.Action.*;
import java.util.Set;
public class ApprovalRulesCheck {
 static int n;
 static String base="procurement.approve", manager="procurement.manager.approve", director="procurement.director.approve", executive="procurement.executive.approve";
 static void check(boolean ok,String label){if(!ok)throw new AssertionError(label);n++;System.out.println("PASS: "+label);}
 static void deny(Runnable r,String label){try{r.run();}catch(IllegalArgumentException e){check(true,label);return;}throw new AssertionError(label);}
 static ApprovalRules.Outcome run(String role,Set<String> roles,String actor,int quorum,int votes,boolean voted,ApprovalRules.Action action){return ApprovalRules.decide(role,roles,actor,"alex","creator",quorum,votes,voted,action);}
 public static void main(String[] args){
  check(run(base,Set.of(base),"h",1,0,false,APPROVE).status().equals("APPROVED"),"Single vote completes quorum");
  check(run(base,Set.of(base),"h",2,0,false,APPROVE).status().equals("PENDING"),"First of two votes remains pending");
  check(run(base,Set.of(base),"h",2,1,false,APPROVE).approvals()==2,"Distinct final vote completes quorum");
  check(run(base,Set.of(base),"h",2,1,false,REJECT).status().equals("REJECTED"),"Rejection after partial quorum");
  check(run(base,Set.of(base),"h",2,0,false,ESCALATE).role().equals(manager),"Escalation to manager");
  check(run(manager,Set.of(manager),"h",2,0,false,ESCALATE).role().equals(director),"Escalation to director");
  check(run(director,Set.of(director),"h",2,0,false,ESCALATE).role().equals(executive),"Escalation to executive");
  deny(()->run(executive,Set.of(executive),"h",1,0,false,ESCALATE),"Executive cannot escalate");
  deny(()->run(base,Set.of(base),"h",2,1,false,ESCALATE),"Escalation after vote denied");
  deny(()->run(base,Set.of(base),"h",2,1,true,APPROVE),"Duplicate vote denied");
  deny(()->run(base,Set.of(base),"alex",1,0,false,APPROVE),"Submitter self approval denied");
  deny(()->run(base,Set.of(base),"creator",1,0,false,REJECT),"Creator self decision denied");
  deny(()->run(manager,Set.of(base),"h",1,0,false,APPROVE),"Lower role denied");
  deny(()->run(base,Set.of(manager),"h",1,0,false,APPROVE),"No implicit role inheritance");
  deny(()->run("unknown",Set.of("unknown"),"h",1,0,false,APPROVE),"Unknown role denied");
  deny(()->run(base,Set.of(base),"h",0,0,false,APPROVE),"Zero quorum denied");
  deny(()->run(base,Set.of(base),"h",1,1,false,APPROVE),"Already complete quorum denied");
  deny(()->run(base,Set.of(base),"h",1,-1,false,APPROVE),"Negative votes denied");
  deny(()->run(base,Set.of(base),"",1,0,false,APPROVE),"Blank actor denied");
  deny(()->run(base,Set.of(base),"h",1,0,false,null),"Missing action denied");
  System.out.println("PASS: "+n+" deterministic approval checks");
 }
}
