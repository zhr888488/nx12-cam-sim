using System;
using System.IO;
using System.Linq;
using Timer=System.Windows.Forms.Timer;
using NXOpen;
using NXOpen.UF;
using Op=NXOpen.CAM.Operation;
using Proc=System.Diagnostics.Process;
public class LiveCam {
 // Target the native frame of this NX session, not a transient progress dialog.
 [System.Runtime.InteropServices.DllImport("user32.dll")]
 static extern uint GetWindowThreadProcessId(IntPtr hwnd,out uint pid);
 [System.Runtime.InteropServices.DllImport("user32.dll")]
 static extern bool IsWindowEnabled(IntPtr hwnd);
 [System.Runtime.InteropServices.DllImport("user32.dll",EntryPoint="PostMessageW")]
 static extern bool PostMessage(IntPtr hwnd,uint msg,IntPtr command,IntPtr data);
 static void RequestExit(int processId){
    var hwnd=NXOpenUI.FormUtilities.GetDefaultParentWindowHandle();
    uint owner;
    if(hwnd==IntPtr.Zero || GetWindowThreadProcessId(hwnd,out owner)==0 || owner!=(uint)processId || !IsWindowEnabled(hwnd))
        throw new Exception("Independent NX main window is not ready for exit");
    const uint WM_SYSCOMMAND=0x0112;
    const int SC_CLOSE=0xF060;
    if(!PostMessage(hwnd,WM_SYSCOMMAND,new IntPtr(SC_CLOSE),IntPtr.Zero))
        throw new Exception("Cannot request a normal NX exit");
 }
 static string job,dir,script,saved;
 static System.Threading.Mutex lease;
 static Timer timer;
 static Session s;
 static UFSession uf;
 static Part p;
 // SaveAs and an IPW witness can unload and reload template part wrappers.
 // Remember only approved dependencies observed during controlled NX calls.
 static readonly System.Collections.Generic.HashSet<string> loaded=
    new System.Collections.Generic.HashSet<string>(StringComparer.OrdinalIgnoreCase);
 static string Key(BasePart v){return v.Leaf+"|"+v.FullPath;}
 static void Inspect(string phase,bool prepare,bool probe){
    var parts=s.Parts.ToArray();
    Log(phase+": "+String.Join(", ",parts.Select(v=>v.Leaf)));
    foreach(var v in parts){
       if(v==p)continue;
       var key=Key(v);
       if(loaded.Contains(key))continue;
       bool template=probe && String.Equals(v.Leaf,"mill_contour",StringComparison.OrdinalIgnoreCase);
       if(!(prepare && Dependency(v)) && !template)
           throw new Exception("Unexpected NX reference at "+phase+": "+v.Leaf);
       loaded.Add(key);
    }
 }
 static bool Dependency(BasePart part){
    var name=part.Leaf.ToLowerInvariant();
    if(ops.Any(op=>String.Equals(part.Leaf,op.GetParent(NXOpen.CAM.CAMSetup.View.MachineTool).Name+"-1",StringComparison.OrdinalIgnoreCase)))return true;
    return name=="mill_contour" || name=="mill_planar" || name=="hole_making" || name.StartsWith("sim01_") || name.StartsWith("sim06_");
 }

 static Op[] ops; static string[] axes,modes;
 static int step=-3,index=0;
 static void Log(string msg){File.AppendAllText(Path.Combine(dir,"live.log"),DateTime.Now.ToString("s")+" "+msg+"\r\n");}
 public static int Startup(){
    job=Environment.GetEnvironmentVariable("NX12_LIVE_ACTIVE");
    if(String.IsNullOrEmpty(job)||job!=Environment.GetEnvironmentVariable("NX12_JOB_DIR"))return 0;
    script=Environment.GetEnvironmentVariable("NX12_LIVE_JOURNAL");dir=Path.Combine(job,"display");
    // Retain the lock if the worker exits before this process.
    if(lease!=null)return 0;
    lease=System.Threading.Mutex.OpenExisting(@"Local\Nx12CamSimJournal");
    Log("start "+Proc.GetCurrentProcess().Id);timer=new Timer();timer.Interval=4000;timer.Tick+=Tick;timer.Start();return 0;
 }
 public static int GetUnloadOption(string dummy){return (int)Session.LibraryUnloadOption.AtTermination;}
 // Keep progress available to CLI and MCP without an extra NX window.
 static void Status(string t,string d){Log(t+" : "+d);}
 static void Delay(int ms){timer.Interval=ms;timer.Start();}
 static void Guard(){if(p==null || s.Parts.Display!=p || s.Parts.Work!=p || !String.Equals(p.FullPath,Path.Combine(job,"raw.prt"),StringComparison.OrdinalIgnoreCase))throw new Exception("Part switched; stopping");}
 static void Run(string expected){var response=s.Execute(script,"","live_step",new object[0]);Log("python "+response);if((string)response!=expected)throw new Exception("Journal failed, see build.log");}
 static void Orient(){
    double[] v=axes[index].Split(' ').Select(t=>double.Parse(t,System.Globalization.CultureInfo.InvariantCulture)).ToArray();
    double x=v[0]-.4*v[1],y=v[1]+.4*v[0],z=.46;
    if(Math.Abs(v[2])>.9){x=.57;y=.78;z=v[2]*1.48;}
    var m=new Matrix3x3();double r=Math.Sqrt(x*x+y*y),l=Math.Sqrt(r*r+z*z);
    m.Xx=-y/r;m.Xy=x/r;m.Xz=0;m.Zx=x/l;m.Zy=y/l;m.Zz=z/l;
    m.Yx=-z*x/(r*l);m.Yy=-z*y/(r*l);m.Yz=r/l;
    var view=p.ModelingViews.WorkView;view.Orient(m);view.Fit();view.SetScale(view.Scale*.89);
 }
 static void Capture(string name){if(Environment.GetEnvironmentVariable("NX12_LIVE_CAPTURE")=="1")uf.Disp.CreateImage(Path.Combine(dir,name+".png"),UFDisp.ImageFormat.Png,UFDisp.BackgroundColor.Original);}
 static Body[] shown;
 static NXOpen.Facet.FacetedBody frame;
 static Session.UndoMarkId lastMark;
 static bool witness;
 static double previous;
 static Op LastProbe(){
    lastMark=s.SetUndoMark(Session.MarkVisibility.Invisible,"Temporary IPW inspection");witness=true;
    Inspect("Before IPW probe",false,false);
    var coll=p.CAMSetup.CAMOperationCollection;
    var temp=coll.Create(ops.Last().GetParent(NXOpen.CAM.CAMSetup.View.ProgramOrder),
        ops.First().GetParent(NXOpen.CAM.CAMSetup.View.MachineMethod),
        ops.First().GetParent(NXOpen.CAM.CAMSetup.View.MachineTool),
        ops.Last().GetParent(NXOpen.CAM.CAMSetup.View.Geometry),"mill_contour","CAVITY_MILL",
        NXOpen.CAM.OperationCollection.UseDefaultName.False,"IPW_TEMP");
    var b=coll.CreateCavityMillingBuilder(temp);
    try{b.CutParameters.IpwType=NXOpen.CAM.CutParametersIpwTypes.ThreeDimension;b.Commit();}finally{b.Destroy();}
    // The final witness may load the cavity template into a drilling session.
    Inspect("After IPW probe",false,true);
    return temp;
 }
 static void ShowCut(string counter){
    var op=ops[index];s.CAMSession.PathDisplay.HideToolPath(op);
    var input=(NXOpen.Facet.FacetedBody)op.GetInputIpw();double before=input.Volume;
    if(index>0 && Math.Abs(before-previous)>.01)throw new Exception("Inconsistent IPW at "+op.Name);
    var next=index+1<ops.Length ? ops[index+1] : LastProbe();
    frame=(NXOpen.Facet.FacetedBody)next.GetInputIpw();double after=frame.Volume;
    if(!(after>0 && after<=before+.001))throw new Exception("Invalid IPW at "+op.Name);
    previous=after;
    shown=p.Bodies.ToArray().Where(b=>!b.IsBlanked).ToArray();
    foreach(var b in shown)b.Blank();
    foreach(var v in p.ModelingViews.WorkView.AskVisibleObjects().OfType<NXOpen.Facet.FacetedBody>())v.Blank();
    frame.Unblank();Orient();uf.Disp.RegenerateDisplay();
    var fmt=System.Globalization.CultureInfo.InvariantCulture;
    File.AppendAllText(Path.Combine(dir,"ipw.tsv"),String.Join("\t",op.Name,before.ToString("R",fmt),after.ToString("R",fmt))+"\r\n");
    Status(counter+"   切后工件 · 3D IPW",String.Format("本序去料 {0:N2}   /   剩余 {1:N2} mm³",before-after,after));
 }
 static void Restore(){
    frame.Blank();frame=null;
    foreach(var b in shown)b.Unblank();
    if(witness){s.UndoToMark(lastMark,null);s.DeleteUndoMark(lastMark,null);witness=false;}
    uf.Disp.RegenerateDisplay();
 }
 static void Tick(object sender,EventArgs ev){timer.Stop();try{
   if(step==-3){
    s=Session.GetSession();uf=UFSession.GetUFSession();if(s.Parts.Display!=null||s.Parts.ToArray().Length!=0)throw new Exception("Expected empty NX session");
    Status("01    打开零件","正在载入独立副本，不修改原件");PartLoadStatus st;
    p=(Part)s.Parts.OpenBaseDisplay(Path.Combine(job,"raw.prt"),out st);int missing=st.NumberUnloadedParts;st.Dispose();if(missing!=0)throw new Exception("Incomplete part");
    p.ModelingViews.WorkView.Fit();step++;Delay(1900);return;
   }
   if(step==3){
    // NX holds machine assembly and template references until normal exit.
    // Never discard parts or answer a save prompt from the application.
    Inspect("Exit check",false,false);
    if(p!=s.Parts.Display || p!=s.Parts.Work || !String.Equals(p.FullPath,saved,StringComparison.OrdinalIgnoreCase))
        throw new Exception("Work or display part changed before exit");
    var proc=Proc.GetCurrentProcess();
    RequestExit(proc.Id);
    File.WriteAllText(Path.Combine(dir,"complete.txt"),proc.Id.ToString());Log("complete");return;
   }
   Guard();
   if(step==-2){Capture("raw");Status("02    建毛坯 · 选机床与刀具","正在建立工序和绑定加工毛坯");Run("prepared");Guard();ops=p.CAMSetup.CAMGroupCollection.ToArray().Single(g=>g.Name=="PROGRAM").GetMembers().Cast<Op>().ToArray();Inspect("Loaded",true,false);s.ListingWindow.CloseWindow();modes=File.ReadAllLines(Path.Combine(dir,"modes.txt"));axes=File.ReadAllLines(Path.Combine(dir,"axes.txt"));s.ApplicationSwitchImmediate("UG_APP_MANUFACTURING");step++;Delay(2100);return;}
   if(step==-1){
    var program=p.CAMSetup.CAMGroupCollection.ToArray().Single(g=>g.Name=="PROGRAM");
    if(!program.GetMembers().Cast<Op>().SequenceEqual(ops))throw new Exception("Program changed");
    uf.UiOnt.SwitchView(UFUiOnt.TreeMode.Order);uf.UiOnt.ExpandView();
    Status("03    工序已建立",ops.Length+" 道工序  /  毛坯透明度 75%");Capture("stock");step++;Delay(2000);return;
   }
   if(index<ops.Length){
    var op=ops[index];string counter=String.Format("{0:00} / {1:00}",index+1,ops.Length);
    if(step==0){Orient();uf.Disp.RegenerateDisplay();Status(counter+"   生成刀路",op.Name);step=1;Delay(350);return;}
    if(step==1 || step==5){
      p.CAMSetup.GenerateToolPath(new Op[]{op});Guard();double length=op.GetToolpathLength();
      if(step==1 && length==0 && index>0 && (modes[index]=="REST" || modes[index]=="BLEND")){
        double incoming=((NXOpen.Facet.FacetedBody)op.GetInputIpw()).Volume;
        if(!(incoming>0 && Math.Abs(previous-incoming)<.01))throw new Exception("Invalid retry IPW");
        Status(counter+"   空刀轨 · 核对余料后重试一次",op.Name);
        File.AppendAllText(Path.Combine(dir,"retries.txt"),op.Name+"\r\n");step=5;Delay(900);return;
      }
      if(!op.AskPathExists()||!(length>0 && length<double.PositiveInfinity))throw new Exception("No path: "+op.Name);
      uf.UiOnt.Refresh();Status(counter+"   已生成 · 刀轨回放",op.Name+"    /    "+op.GetToolpathLength().ToString("F1")+" mm");
      p.CAMSetup.ReplayToolPath(new Op[]{op});step=2;Delay(1600);return;}
    if(step==2){
      Capture((index+1).ToString("00")+"-path");Status(counter+"   计算切后工件",op.Name);
      ShowCut(counter);step=4;Delay(index+1==ops.Length?3600:2000);return;
    }
    Capture((index+1).ToString("00")+"-ipw");Restore();index++;step=0;Delay(350);return;
   }
   Inspect("Before save",false,false);
   Status("04    检查材料去除与刀路","正在测量 IPW、检查过切和碰撞并保存副本");Run("saved");
   if(s.Parts.Work!=p||s.Parts.Display!=p||!(new string[]{"candidate.prt","trial.prt"}).Any(n=>String.Equals(p.FullPath,Path.Combine(job,n),StringComparison.OrdinalIgnoreCase)))throw new Exception("Unexpected output");
   Status("05    已保存 · 尚未交付","接下来由独立进程重开并验证，结果以报告为准");Capture("saved");
   saved=p.FullPath;
   using(var hash=System.Security.Cryptography.SHA256.Create())using(var stream=File.OpenRead(saved)){
    File.WriteAllText(Path.Combine(dir,"saved.sha256"),BitConverter.ToString(hash.ComputeHash(stream)).Replace("-","").ToLowerInvariant());
   }
   step=3;Delay(1700);return;
 }catch(Exception err){Log(err.ToString());File.WriteAllText(Path.Combine(dir,"failed.txt"),err.ToString());Status("前台任务已停止","未交付。请检查日志，关闭本次独立窗口。");}}
}
