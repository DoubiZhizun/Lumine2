// Disposable synthetic desktop test. No network, credentials or game data.
using System;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Web.Script.Serialization;
using System.Windows.Forms;

public class Lumine2Smoke : Form {
    const string Root = @"C:\Lumine2";
    static readonly JavaScriptSerializer Json = new JavaScriptSerializer();
    static readonly Encoding Utf8 = new UTF8Encoding(false);
    readonly Timer timer = new Timer();
    readonly DateTime started = DateTime.UtcNow;
    [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern bool EnumDisplaySettings(string name,int mode,IntPtr dev);
    [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern int ChangeDisplaySettings(IntPtr dev,int flags);
    [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr window, out uint processId);
    [DllImport("user32.dll")] static extern short GetAsyncKeyState(int vkey);
    [StructLayout(LayoutKind.Sequential)] struct Point { public int X, Y; }
    [DllImport("user32.dll")] static extern bool GetCursorPos(out Point point);
    static long Now() { return (long)(DateTime.UtcNow-new DateTime(1970,1,1)).TotalMilliseconds; }
    static int Set1080() {
        IntPtr p=Marshal.AllocHGlobal(220);
        try {
            Marshal.Copy(new byte[220],0,p,220); Marshal.WriteInt16(p,68,220);
            if(!EnumDisplaySettings(null,-1,p)) return -99;
            Marshal.WriteInt32(p,172,1920); Marshal.WriteInt32(p,176,1080);
            Marshal.WriteInt32(p,72,Marshal.ReadInt32(p,72)|0x180000);
            return ChangeDisplaySettings(p,0);
        } finally { Marshal.FreeHGlobal(p); }
    }
    static void Log(string kind, object value) {
        File.AppendAllText(Path.Combine(Root,"smoke-events.jsonl"), Json.Serialize(new Dictionary<string,object> {
            {"time",Now()},{"kind",kind},{"value",value}})+"\n", Utf8);
    }
    public Lumine2Smoke() {
        Directory.CreateDirectory(Root); Log("resolution-result", Set1080());
        ImeMode=ImeMode.Disable; Text="Lumine2 synthetic input test"; FormBorderStyle=FormBorderStyle.None;
        WindowState=FormWindowState.Maximized; KeyPreview=true; TopMost=true; BackColor=Color.Black;
        KeyDown += (s,e)=>Log("key-down",e.KeyCode.ToString());
        KeyUp += (s,e)=>Log("key-up",e.KeyCode.ToString());
        MouseDown += (s,e)=>{Log("button-down",e.Button.ToString());Log("button-down-position",new int[]{e.X,e.Y});};
        MouseUp += (s,e)=>Log("button-up",e.Button.ToString());
        MouseWheel += (s,e)=>Log("wheel",e.Delta);
        MouseMove += (s,e)=>Log("move",new int[]{e.X,e.Y});
        Shown += (s,e)=>{Activate();Focus();timer.Start();Log("shown",true);};
        timer.Interval=100;
        timer.Tick += (s,e)=>{
            string path=Path.Combine(Root,"smoke-state.json"), tmp=path+".tmp";
            uint foregroundPid; GetWindowThreadProcessId(GetForegroundWindow(),out foregroundPid);
            Point cursor; GetCursorPos(out cursor);
            try {
            File.WriteAllText(tmp,Json.Serialize(new Dictionary<string,object>{
                {"width",Screen.PrimaryScreen.Bounds.Width},{"height",Screen.PrimaryScreen.Bounds.Height},
                {"wDown",GetAsyncKeyState(0x57)<0},{"shiftDown",GetAsyncKeyState(0x10)<0},
                {"leftDown",GetAsyncKeyState(1)<0},{"rightDown",GetAsyncKeyState(2)<0},
                {"cursor",new int[]{cursor.X,cursor.Y}},
                {"foreground",GetForegroundWindow()==Handle},{"foregroundProcess",System.Diagnostics.Process.GetProcessById((int)foregroundPid).ProcessName},{"time",Now()}}),Utf8);
            if(File.Exists(path)) File.Replace(tmp,path,null); else File.Move(tmp,path);
            } catch(IOException) {
                // A QGA reader may hold the destination without delete sharing.
                // Skip this sample and retry next tick; never open a modal error
                // dialog that would steal focus from the synthetic test.
            }
            if((DateTime.UtcNow-started).TotalMinutes>10) Close();
        };
        FormClosed += (s,e)=>timer.Stop();
    }
    protected override void OnPaint(PaintEventArgs e) {
        base.OnPaint(e);
        e.Graphics.FillRectangle(Brushes.Red,0,0,640,200);
        e.Graphics.FillRectangle(Brushes.Lime,640,0,640,200);
        e.Graphics.FillRectangle(Brushes.Blue,1280,0,640,200);
        using(Font font=new Font("Arial",24))
            e.Graphics.DrawString("Lumine2 Windows desktop smoke / virtual display",font,Brushes.White,80,260);
    }
    [STAThread] public static void Main() { Application.Run(new Lumine2Smoke()); }
}
