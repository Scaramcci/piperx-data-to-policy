"""Six-axis PiPER X simulation from one saved C prediction. No robot I/O."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import time
import xml.etree.ElementTree as ET

os.environ.setdefault("MUJOCO_GL", "egl")
import mujoco as mj
import numpy as np

if __package__:
    from . import check_c_rpc as rpc
else:
    import check_c_rpc as rpc

ROOT = Path(__file__).resolve().parents[1]
ASSET = ROOT.parent/"Teleop_Data_Collection/third_party/agilex-arm-gravity-compensation/piper_x_description"
PREVIEWS = ROOT/"outputs/P6-02/preview"
FPS = 30
SUBSTEPS = 20


def prediction(folder):
    req = json.loads((folder/"request_1.json").read_bytes())
    resp = json.loads((folder/"response_1.json").read_bytes())
    rpc.require(req["pin"] == rpc.PIN and req["seq"] == 1 and len(req["observations"]) == 1,
                "expected a single C/6000 observation")
    obs = req["observations"][0]
    rpc.require(obs["task"] in rpc.TASKS, "unknown task")
    # This is an archived response, so verify its identity and shapes without
    # treating the original observation as a live sensor reading.
    y = rpc.verify_response(req, resp, float("inf"))[0]
    return rpc.numeric(obs["state"], (7,))[:6].copy(), y[:, :6].copy(), resp["id"]


def create_model():
    """Use the local no-gripper URDF for frames, limits and link inertias."""
    urdf = ET.parse(ASSET/"urdf/piper_x_description_no_gripper.urdf")
    scene = ET.fromstring('''<mujoco model="PiPER X simulation">
      <compiler angle="radian" eulerseq="XYZ"/>
      <option integrator="implicitfast"/>
      <visual><global offwidth="960" offheight="600" fovy="36"/>
        <quality shadowsize="1024" offsamples="2"/>
        <headlight ambient=".39 .41 .45" diffuse=".52 .53 .54" specular=".17 .17 .17"/>
      </visual>
      <asset>
        <texture name="tiles" type="2d" builtin="checker" rgb1=".16 .21 .27" rgb2=".18 .23 .29"
                 width="256" height="256"/>
        <material name="mat" texture="tiles" texrepeat="9 9" texuniform="true"/>
      </asset>
      <worldbody>
        <light pos="0 -0.5 1.2" dir="0 0.3 -1" directional="true" diffuse=".68 .66 .62"/>
        <geom type="plane" size="0 0 .01" material="mat" pos="0 0 -.001"/>
        <body name="base_link"/>
      </worldbody>
      <actuator/>
    </mujoco>''')
    bodies = {"base_link": scene.find("worldbody/body")}
    for j in urdf.findall("joint"):
        name = j.find("child").get("link")
        origin = j.find("origin")
        b = ET.SubElement(bodies[j.find("parent").get("link")], "body", name=name,
                          pos=origin.get("xyz"), euler=origin.get("rpy"), gravcomp="1")
        bodies[name] = b
        lim = j.find("limit")
        ET.SubElement(b, "joint", name=j.get("name"), type="hinge", axis=j.find("axis").get("xyz"),
                      range=lim.get("lower")+" "+lim.get("upper"), armature=".012")
        # Simulation-only position servos, not hardware parameters.
        ET.SubElement(scene.find("actuator"), "position", joint=j.get("name"), kp="140",
                      dampratio="1", forcerange="-"+lim.get("effort")+" "+lim.get("effort"))
    for link in urdf.findall("link"):
        name = link.get("name")
        b = bodies[name]
        if name != "base_link":
            src = link.find("inertial")
            inertia = src.find("inertia")
            ET.SubElement(b, "inertial", pos=src.find("origin").get("xyz"),
                          mass=src.find("mass").get("value"),
                          fullinertia=" ".join(inertia.get(k) for k in ("ixx","iyy","izz","ixy","ixz","iyz")))
        mesh = ASSET/"meshes"/((name if name=="base_link" else name.capitalize())+".STL")
        ET.SubElement(scene.find("asset"), "mesh", name=name, file=str(mesh))
        color = ".18 .28 .39 1" if name in ("base_link","link1","link5") else ".8 .86 .93 1"
        ET.SubElement(b, "geom", type="mesh", mesh=name, pos=link.find("visual/origin").get("xyz"),
                      rgba=color, contype="0", conaffinity="0")
    ET.SubElement(bodies["link6"], "site", name="flange", size=".012", rgba="1 .42 .07 1")
    model = mj.MjModel.from_xml_string(ET.tostring(scene, encoding="unicode"))
    model.opt.timestep = 1/(FPS*SUBSTEPS)
    rpc.require([model.joint(i).name for i in range(model.njnt)] ==
                [f"joint{i}" for i in range(1,7)] and model.nu==6, "unexpected arm")
    return model


def simulate(model, start, targets):
    rpc.numeric(start,(6,))
    rpc.numeric(targets,(50,6))
    d = mj.MjData(model)
    d.qpos[:] = d.ctrl[:] = start
    mj.mj_forward(model,d)
    q = [d.qpos.copy()]
    path = [d.site("flange").xpos.copy()]
    for goal in targets:
        d.ctrl[:] = goal
        mj.mj_step(model, d, nstep=SUBSTEPS)
        mj.mj_forward(model,d)
        q.append(d.qpos.copy())
        path.append(d.site("flange").xpos.copy())
    rpc.require(np.isfinite(q).all() and np.isfinite(path).all() and not d.warning.number.any(),
                "invalid simulation")
    return np.asarray(q), np.asarray(path)


def render(model, q, path, folder, first_only):
    import cv2
    cam = mj.MjvCamera()
    cam.lookat[:] = (.12, -.08, .245)
    cam.distance,cam.azimuth,cam.elevation = 1.14, 68, -19
    d = mj.MjData(model)
    cmd = ["ffmpeg","-nostdin","-loglevel","error","-f","rawvideo","-pix_fmt","rgb24",
           "-s","960x600","-r","15","-i","pipe:0","-an","-c:v","libx264","-crf","17",
           "-pix_fmt","yuv420p","-movflags","+faststart",str(folder/"motion.mp4")]
    with mj.Renderer(model,height=600,width=960) as renderer, subprocess.Popen(cmd,stdin=subprocess.PIPE) as ff:
        for i, current in enumerate(q):
            d.qpos[:] = current
            mj.mj_forward(model,d)
            renderer.update_scene(d,camera=cam)
            scene = renderer.scene
            for a,b in zip(path[:i],path[1:i+1]):
                if np.linalg.norm(a-b)<1e-7:
                    continue
                g = scene.geoms[scene.ngeom]
                mj.mjv_initGeom(g,mj.mjtGeom.mjGEOM_CAPSULE,np.zeros(3),np.zeros(3),
                                np.eye(3).ravel(),np.array([1,.48,.11,1],np.float32))
                mj.mjv_connector(g,mj.mjtGeom.mjGEOM_CAPSULE,.0025,a,b)
                scene.ngeom += 1
            image=renderer.render()
            image[:53]=(17,27,40)
            image[-38:]=(17,27,40)
            def label(txt, x, y, scale, color=(235,240,245)):
                cv2.putText(image,txt,(x,y),cv2.FONT_HERSHEY_SIMPLEX,scale,color,1,cv2.LINE_AA)
            label("PiPER X    /    MuJoCo simulation",24,33,.65)
            label("C 6000    |    6 axes    |    0.5x",635,33,.56)
            if first_only:
                label("First target only",435,33,.53,(255,186,109))
            length = np.linalg.norm(path[i]-path[0])*1000
            label(f"Step  {i:02d} / 50",24,587,.52)
            label(f"Flange displacement   {length:.1f} mm",605,587,.53,(255,186,109))
            cv2.line(image,(190,580),(555,580),(67,83,98),4)
            cv2.line(image,(190,580),(190+round(365*i/50),580),(243,150,63),4)
            if i in (0,25,50):
                cv2.imwrite(str(folder/f"frame_{i}.png"),cv2.cvtColor(image,cv2.COLOR_RGB2BGR))
            ff.stdin.write(image.tobytes() * (10 if i in (0,50) else 1))
        ff.stdin.close()
        if ff.wait():
            raise RuntimeError("ffmpeg failed")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    src=parser.add_mutually_exclusive_group()
    src.add_argument("--input",type=Path,help="existing C preview directory")
    src.add_argument("--infer",action="store_true",help="run C on archived cameras via SSH first")
    parser.add_argument("--first", action="store_true", help="hold only the first predicted target in simulation")
    parser.add_argument("--play",action="store_true",help="open the MP4 in the desktop player")
    args=parser.parse_args()
    if args.infer:
        # A new model call on archived observations, never live hardware.
        env=dict(os.environ, PI05_PREVIEW_RESULT="1")
        proc=subprocess.Popen(["bash","scripts/pi05_preview.sh","r","--replay"],cwd=ROOT,
                              stdout=subprocess.PIPE,text=True,env=env)
        folder=None
        for line in proc.stdout:
            print(line,end="",flush=True)
            if line.startswith("PI05_OUTPUT="):
                folder=Path(line.strip().split("=",1)[1])
        if proc.wait() or folder is None:
            raise SystemExit("远程推理未完成")
    else:
        folder=args.input or next((p for p in sorted(PREVIEWS.glob("*_field_*"),reverse=True)
                                   if (p/"report.json").exists()),None)
        if folder is None:
            parser.error("没有现场预测，请指定 --input 或 --infer")
    start,targets,request_id=prediction(folder)
    if args.first:
        targets = np.repeat(targets[:1], len(targets), axis=0)
    model=create_model()
    q,path=simulate(model,start,targets)
    out=ROOT/"outputs/P6-02/motion_sim"/str(time.time_ns())
    out.mkdir(mode=0o700,parents=True)
    render(model,q,path,out,args.first)
    report=dict(simulation_only=True,source=str(folder.resolve()),request_id=request_id,
                model=rpc.PIN["expert"],steps=len(targets),simulated_seconds=len(targets)/FPS,
                gripper=False,can_sends=0,goals_used=1 if args.first else len(targets),
                first_delta_deg=np.rad2deg(targets[0]-start).tolist(),
                axis_span_deg=np.rad2deg(np.ptp(q,axis=0)).tolist(),
                flange_distance_mm=float(1000*np.linalg.norm(path[-1]-path[0])),
                flange_path_mm=float(1000*np.linalg.norm(np.diff(path,axis=0),axis=1).sum()))
    (out/"report.json").write_bytes(rpc.encode(report))
    print("仿真完成。没有连接机械臂。六轴角度变化范围（度）",np.round(report["axis_span_deg"],2))
    print(out/"motion.mp4")
    if args.play:
        subprocess.run(["xdg-open",str(out/"motion.mp4")],check=True)


if __name__=="__main__":
    main()
