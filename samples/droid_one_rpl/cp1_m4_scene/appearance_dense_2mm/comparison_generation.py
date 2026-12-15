from pathlib import Path
import json
import cv2
import numpy as np
root = Path(__file__).resolve().parent
previous = root.parent / "appearance_m3_masks"
regions = json.loads((root / "color_regions.json").read_text())["regions"]
for role in ("ext1", "ext2"):
    real = cv2.imread(str(root / f"{role}_000000_left.png"))
    old = cv2.imread(str(previous / "renders" / f"{role}.png"))
    new = cv2.imread(str(root / "renders" / f"{role}.png"))
    for oid in ("beverage_can", "receiving_bowl"):
        region = next(r for r in regions if r["object_id"] == oid and r["observation_id"] == f"{role}_000000")
        xy = np.concatenate(region["polygons"])
        x0,y0 = np.maximum(0, xy.min(axis=0).astype(int)-25)
        x1,y1 = np.minimum([real.shape[1],real.shape[0]], xy.max(axis=0).astype(int)+26)
        panels=[]
        for label, frame in (("REAL",real),("PREVIOUS",old),("2MM + MATERIAL",new)):
            panel=cv2.resize(frame[y0:y1,x0:x1],None,fx=3,fy=3,interpolation=cv2.INTER_NEAREST)
            panel=cv2.copyMakeBorder(panel,30,0,0,0,cv2.BORDER_CONSTANT,value=(245,245,245))
            cv2.putText(panel,label,(5,21),cv2.FONT_HERSHEY_SIMPLEX,.45,(20,20,20),1)
            panels.append(panel)
        cv2.imwrite(str(root / "renders" / f"{role}_{oid}_previous_vs_dense.jpg"),np.hstack(panels))
