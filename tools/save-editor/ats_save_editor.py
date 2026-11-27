from __future__ import annotations
import argparse, difflib, json, os, shutil, subprocess, sys, tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
SRC=ROOT/"tools"/"scs-save-inspector"/"src"
if str(SRC) not in sys.path: sys.path.insert(0,str(SRC))
from scs_save_inspector.save_format import detect_format, PLAINTEXT
from scs_save_inspector.sii_parser import parse_text

class SaveEditorError(RuntimeError): pass

def decoder():
    roots=[Path(__file__).with_name("scs_tool.exe"), Path(sys.executable).with_name("scs_tool.exe"), Path.cwd()/"scs_tool.exe"]
    if getattr(sys, "_MEIPASS", None): roots.insert(0, Path(sys._MEIPASS)/"scs_tool.exe")
    for p in roots:
        if p.exists(): return p
    return None

def text_of(path):
    raw=path.read_bytes(); fmt=detect_format(raw)
    if fmt==PLAINTEXT: return raw.decode("utf-8"),fmt
    tool=decoder()
    if not tool: raise SaveEditorError("BSII/ScsC detected but scs_tool.exe is missing.")
    with tempfile.TemporaryDirectory(prefix="ats-save-editor-") as td:
        out=Path(td)/"decoded.sii"
        r=subprocess.run([str(tool),"sii",str(path),str(out)],capture_output=True,text=True)
        if r.returncode or not out.exists(): raise SaveEditorError(r.stderr.strip() or r.stdout.strip() or "SII decoder failed")
        return out.read_text(encoding="utf-8"),fmt

def matches(text,unit_type,attribute,unit_id=None):
    result=[]
    for u in parse_text(text):
        if u.unit_type==unit_type and (unit_id is None or u.unit_id==unit_id):
            vals=u.values(attribute)
            if vals: result.append((u,vals[0]))
    return result

def replace_field(text,u,attribute,value):
    import re
    lines=text.splitlines(); start=u.start_line-1; end=u.end_line-1
    pat=re.compile(r"^(\\s*)"+re.escape(attribute)+r"\\s*:\\s*(.*?)\\s*$")
    body=[]; done=False
    for line in lines[start+1:end]:
        m=None if done else pat.match(line)
        if m:
            body.append(f"{m.group(1)}{attribute}: {value}"); done=True
        else: body.append(line)
    if not done:
        indent="  "
        if body:
            lead=body[0][:len(body[0])-len(body[0].lstrip())]
            indent=lead or indent
        body.append(f"{indent}{attribute}: {value}")
    out=lines[:start+1]+body+lines[end:]
    result="\\n".join(out)
    return result+("\\n" if text.endswith("\\n") else "")

def read_field(path,unit_type="economy",attribute="money_account",unit_id=None):
    text,fmt=text_of(path); m=matches(text,unit_type,attribute,unit_id)
    if not m: raise SaveEditorError(f"Field not found: {unit_type}.{attribute}")
    if len(m)>1: raise SaveEditorError("Field is ambiguous; specify --unit-id.")
    return m[0][0].unit_id,m[0][1],fmt

def edit(path,output,unit_type,attribute,value,unit_id=None,dry=False):
    text,fmt=text_of(path); m=matches(text,unit_type,attribute,unit_id)
    if not m: raise SaveEditorError(f"Field not found: {unit_type}.{attribute}")
    if len(m)>1: raise SaveEditorError("Field is ambiguous; specify --unit-id.")
    u,old=m[0]; new=replace_field(text,u,attribute,value)
    diff="".join(difflib.unified_diff(text.splitlines(True),new.splitlines(True),fromfile=str(path),tofile=str(output)))
    if dry: return {"ok":True,"dry_run":True,"format":fmt,"unit_id":u.unit_id,"attribute":attribute,"old":old,"new":value,"diff":diff}
    if path.resolve()==output.resolve(): raise SaveEditorError("Refusing in-place write.")
    backup=Path(str(path)+".bak"); shutil.copy2(path,backup)
    output.parent.mkdir(parents=True,exist_ok=True)
    tmp=output.with_suffix(output.suffix+".tmp"); tmp.write_text(new,encoding="utf-8",newline="\\n"); os.replace(tmp,output)
    uid,verified,_=read_field(output,unit_type,attribute,u.unit_id)
    if verified!=value: raise SaveEditorError(f"Post-write verification failed: {verified!r}")
    return {"ok":True,"dry_run":False,"format":fmt,"unit_id":uid,"attribute":attribute,"old":old,"new":verified,"output":str(output),"backup":str(backup),"verified":True,"diff":diff}

def gui():
    import tkinter as tk
    from tkinter import filedialog,messagebox,ttk
    root=tk.Tk(); root.title("ATS Driver Expenses - Save Editor"); root.geometry("760x520")
    inp,out,unit,attr,uid,val,status,current=[tk.StringVar() for _ in range(7)]
    unit.set("economy"); attr.set("money_account"); status.set("Select game.sii.")
    def browse_in():
        p=filedialog.askopenfilename(filetypes=[("ATS save","game.sii"),("SII","*.sii"),("All files","*.*")])
        if not p:return
        inp.set(p)
        try:
            i,v,f=read_field(Path(p),unit.get(),attr.get(),uid.get() or None); current.set(f"{v} | unit={i} | format={f}"); val.set(v); status.set("Loaded.")
        except Exception as e: status.set(str(e))
    def browse_out():
        p=filedialog.asksaveasfilename(defaultextension=".sii",filetypes=[("SII","*.sii"),("All files","*.*")])
        if p: out.set(p)
    def read():
        try:
            i,v,f=read_field(Path(inp.get()),unit.get(),attr.get(),uid.get() or None); current.set(f"{v} | unit={i} | format={f}"); val.set(v); status.set("Read-only check OK.")
        except Exception as e: messagebox.showerror("Read failed",str(e))
    def dry():
        try:
            r=edit(Path(inp.get()),Path(out.get()),unit.get(),attr.get(),val.get(),uid.get() or None,True)
            w=tk.Toplevel(root); w.title("Dry-run diff"); w.geometry("900x600"); t=tk.Text(w,wrap="none"); t.pack(fill="both",expand=True); t.insert("1.0",r["diff"]); t.configure(state="disabled")
        except Exception as e: messagebox.showerror("Dry-run failed",str(e))
    def write():
        try:
            if not inp.get() or not out.get(): raise SaveEditorError("Choose input and explicit output copy.")
            if messagebox.askyesno("Confirm","Create backup and write output copy?"):
                r=edit(Path(inp.get()),Path(out.get()),unit.get(),attr.get(),val.get(),uid.get() or None,False); status.set("Written and verified."); messagebox.showinfo("Success",f"Backup: {r['backup']}\\nOutput: {r['output']}\\nVerification: OK")
        except Exception as e: messagebox.showerror("Write failed",str(e))
    f=ttk.Frame(root,padding=14); f.pack(fill="both",expand=True); f.columnconfigure(1,weight=1)
    ttk.Label(f,text="ATS Driver Expenses - Save Editor",font=("Segoe UI",18,"bold")).grid(row=0,column=0,columnspan=3,sticky="w")
    rows=[("Input game.sii",inp,browse_in,"Browse"),("Output copy",out,browse_out,"Browse"),("Unit",unit,None,None),("Attribute",attr,None,None),("Unit ID",uid,None,None),("New value",val,None,None)]
    for n,(label,var,cmd,txt) in enumerate(rows,2):
        ttk.Label(f,text=label).grid(row=n,column=0,sticky="w"); ttk.Entry(f,textvariable=var).grid(row=n,column=1,sticky="ew")
        if cmd: ttk.Button(f,text=txt,command=cmd).grid(row=n,column=2)
    ttk.Label(f,textvariable=current).grid(row=8,column=0,columnspan=3,sticky="w",pady=8)
    b=ttk.Frame(f); b.grid(row=9,column=0,columnspan=3,sticky="w"); ttk.Button(b,text="Read",command=read).pack(side="left",padx=4); ttk.Button(b,text="Dry-run",command=dry).pack(side="left",padx=4); ttk.Button(b,text="Write output copy",command=write).pack(side="left",padx=4)
    ttk.Label(f,textvariable=status,wraplength=700).grid(row=10,column=0,columnspan=3,sticky="w",pady=12); root.mainloop()

def main():
    p=argparse.ArgumentParser(); s=p.add_subparsers(dest="cmd")
    s.add_parser("gui")
    r=s.add_parser("read"); r.add_argument("input"); r.add_argument("--unit-type",default="economy"); r.add_argument("--attribute",default="money_account"); r.add_argument("--unit-id")
    w=s.add_parser("set"); w.add_argument("input"); w.add_argument("output"); w.add_argument("--unit-type",default="economy"); w.add_argument("--attribute",default="money_account"); w.add_argument("--value",required=True); w.add_argument("--unit-id"); w.add_argument("--dry-run",action="store_true")
    a=p.parse_args()
    if a.cmd in (None,"gui"): gui(); return 0
    try:
        if a.cmd=="read": i,v,f=read_field(Path(a.input),a.unit_type,a.attribute,a.unit_id); result={"ok":True,"unit_id":i,"value":v,"format":f}
        else: result=edit(Path(a.input),Path(a.output),a.unit_type,a.attribute,a.value,a.unit_id,a.dry_run)
        print(json.dumps(result,indent=2)); return 0
    except Exception as e: print(json.dumps({"ok":False,"error":str(e)})); return 2
if __name__=="__main__": raise SystemExit(main())
