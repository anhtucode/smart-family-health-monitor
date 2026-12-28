"""Prepare a private NVS image offline. Does not enumerate COM ports or flash hardware."""
from __future__ import annotations
import argparse
import csv
import json
from pathlib import Path
import re
import ssl
import subprocess
import sys
import uuid

ROOT = Path(__file__).resolve().parents[1]
KEYS = {'device_id','wifi_ssid','wifi_password','mqtt_host','mqtt_port','mqtt_password','ca_cert','sda','scl','contact_ir_min'}

def unique_pairs(pairs):
    data = {}
    for key,value in pairs:
        if key in data:raise ValueError('Duplicate config key')
        data[key]=value
    return data

def validate(data: dict) -> dict:
    if not isinstance(data,dict) or set(data)-KEYS:raise ValueError('Unknown configuration key')
    def string(key,low,high):
        v=data.get(key)
        if not isinstance(v,str) or '\0' in v or not low<=len(v.encode('utf-8'))<=high:raise ValueError(f'Invalid {key}')
        return v
    device=string('device_id',36,36)
    if not re.fullmatch(r'[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}',device):raise ValueError('Invalid device_id')
    data=dict(data,device_id=str(uuid.UUID(device)))
    string('wifi_ssid',1,32);string('wifi_password',8,63);string('mqtt_password',32,256)
    host=string('mqtt_host',1,253)
    if not re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?',host):raise ValueError('Invalid mqtt_host')
    ca=string('ca_cert',64,6144)
    # OpenSSL parses the certificate without connecting to the broker.
    ssl.create_default_context(cadata=ca)
    def integer(key,low,high,default):
        value=data.get(key,default)
        if type(value) is not int or not low<=value<=high:raise ValueError(f'Invalid {key}')
        data[key]=value
    integer('mqtt_port',1,65535,8883);integer('sda',0,33,21);integer('scl',0,33,22);integer('contact_ir_min',1,262000,50000)
    pins={4,13,14,16,17,18,19,21,22,23,25,26,27,32,33}
    if data['sda'] not in pins or data['scl'] not in pins or data['sda']==data['scl']:raise ValueError('Invalid I2C pins for esp32dev')
    if len(json.dumps(data,ensure_ascii=False,separators=(',',':')).encode())>8192:raise ValueError('NVS config too large')
    return data

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config',type=Path,required=True);parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args()
    data=validate(json.loads(args.config.read_text(encoding='utf-8-sig'),object_pairs_hook=unique_pairs))
    out=args.out.resolve();allowed=(ROOT/'.runtime/firmware-provisioning').resolve()
    if not out.is_relative_to(allowed) or out==allowed or not out.is_dir() or any(out.iterdir()):raise ValueError('Use a new private directory created by scripts/prepare-firmware.ps1')
    # Only opaque file paths reach the generator, never credentials as arguments.
    config=out/'config.json';config.write_text(json.dumps(data,ensure_ascii=False,separators=(',',':')),encoding='utf-8')
    source=out/'nvs.csv'
    with source.open('w',encoding='utf-8',newline='') as f:
        csv.writer(f).writerows([['key','type','encoding','value'],['fh','namespace','',''],['config','file','binary',str(config)]])
    subprocess.run([sys.executable,'-m','esp_idf_nvs_partition_gen','generate',str(source),str(out/'nvs.bin'),'0x6000'],check=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    if (out/'nvs.bin').stat().st_size!=0x6000:raise ValueError('Unexpected NVS image size')
    print('Private NVS image prepared; no device was flashed.')

if __name__=='__main__':
    try:main()
    except Exception:
        # Generator tracebacks can echo CSV data. Keep errors generic here.
        print('NVS preparation failed. Check the private config and ESP-IDF dependencies; no secrets logged.',file=sys.stderr)
        raise SystemExit(1)
