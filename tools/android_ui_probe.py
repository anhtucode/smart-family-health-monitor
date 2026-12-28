"""Observe and operate only the project-owned APK on its dedicated Android AVD."""
import argparse
import json
import re
import xml.etree.ElementTree as ET

import android_runtime as device


def observe(name):
    device.capture(name)
    path = device.OUT/(name+".xml")
    if not path.is_file():
        raise RuntimeError("No fresh Android UI tree")
    return ET.fromstring(path.read_bytes())


def nodes(tree, *, kind=None):
    return [node for node in tree.iter("node") if node.get("package") == device.PACKAGE
            and (kind is None or node.get("class") == kind)]


def tap(node):
    bounds = re.fullmatch(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]",node.get("bounds",""))
    if not bounds:
        raise RuntimeError("Android control has no usable bounds")
    left,top,right,bottom = map(int,bounds.groups())
    if right <= left or bottom <= top:
        raise RuntimeError("Android control is not visible")
    device.owned()
    device.adb("shell","input","tap",str((left+right)//2),str((top+bottom)//2))


def fill_credentials(register):
    data = json.loads((device.RUNTIME/"test-account.json").read_text(encoding="utf-8"))
    if not re.fullmatch(r"android-native-[a-f0-9]{12}@example\.test",data["email"]):
        raise RuntimeError("Only a dedicated synthetic test account may be used")
    keys = ("name","email","password") if register else ("email","password")
    prefix = "register" if register else "relogin"
    for index,key in enumerate(keys):
        tree = observe(prefix+"-"+key+"-before")
        controls = nodes(tree,kind="android.widget.EditText")
        if (len(controls) != len(keys) or [n.get("password") for n in controls] != ["false"]*(len(keys)-1)+["true"]
                or not any(n.get("content-desc") == "Smart Family Health" for n in nodes(tree))):
            raise RuntimeError("The expected authentication form is not visible")
        tap(controls[index])
        focused = nodes(observe(prefix+"-"+key+"-focused"),kind="android.widget.EditText")
        if len(focused) != len(keys) or focused[index].get("focused") != "true":
            raise RuntimeError("Android form field focus could not be verified")
        device.adb("shell","input","keyevent","123")  # End, then clear our own test field.
        device.adb("shell","input","keyevent",*["67"]*100)
        value = data[key]
        if not re.fullmatch(r"[A-Za-z0-9 @._-]+",value):
            raise RuntimeError("Unexpected test text for the Android input command")
        device.adb("shell","input","text",value.replace(" ","%s"))
        filled = nodes(observe(prefix+"-"+key+"-filled"),kind="android.widget.EditText")
        if key != "password" and filled[index].get("text") != value:
            raise RuntimeError("Android form text does not match the synthetic fixture")
    device.adb("shell","input","keyevent","4")  # Dismiss the test keyboard.
    observe(prefix+"-ready")
    print("Synthetic authentication fields filled; inspect",prefix+"-ready.png before submitting")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("registration","login"))
    args = parser.parse_args()
    device.owned()
    fill_credentials(args.action == "registration")


if __name__ == "__main__":
    main()
