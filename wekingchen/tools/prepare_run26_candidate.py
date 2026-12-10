#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Produce a pinned PJX110 diagnostic boot candidate for OFFLINE inspection only.
No device access, signing, flashing or change to any release gate.
"""
import argparse
import hashlib
import io
import json
import struct
import zipfile
from pathlib import Path

STOCK_ZIP = '42cbd76928f9db6e267fb069ca826a5e3f616889ad8f9bab5090e4bff40a1ac2'
STOCK_BOOT = '10021666724f7865aa2caefd06f3b20bf7d5b61446870ca48e10bed3248d858f'
RUN_ZIP = '28c7428d25252db051d47a52c5628da651c0fd1043cb141cc3b6a38fceb4ee3b'
IMAGE_SHA = '250a472d866ae6a62d3acf31309fda3c6e2204718d3f084b85d1394132026d26'
COMMIT = '81be0c58ce4509ae6974886682aacac7f6b33409'
RELEASE = '6.1.157-android14-11-o-g00d81d97d759'
NAME = 'boot-run26-unsigned-HOLD.img'
PAGE = 4096
MEMBERS = {'Image','vmlinux.symvers','kernel.config','kernelrelease.txt',
           'abi-targeted.json','abi-regression.json','abi-layout.json',
           'module-trust.json','config-drift.json','temporary-boot-identity.json'}

def sha(data):
    return hashlib.sha256(data).hexdigest()

def require(condition, message):
    if not condition:
        raise ValueError(message)

def read_inputs(stock_zip, run_zip):
    stock_blob, run_blob = Path(stock_zip).read_bytes(), Path(run_zip).read_bytes()
    require(sha(stock_blob)==STOCK_ZIP and sha(run_blob)==RUN_ZIP,'input ZIP digest mismatch')
    with zipfile.ZipFile(io.BytesIO(stock_blob)) as z:
        require(len(z.namelist())==1 and z.infolist()[0].file_size==201326592,'stock ZIP layout mismatch')
        stock=z.read(z.namelist()[0])
    require(sha(stock)==STOCK_BOOT,'stock boot digest mismatch')
    with zipfile.ZipFile(io.BytesIO(run_blob)) as z:
        require(len(z.namelist())==12 and set(z.namelist())==MEMBERS|{'SHA256SUMS','provenance.txt'},'run ZIP layout mismatch')
        lines=[line.split() for line in z.read('SHA256SUMS').decode('ascii').splitlines()]
        require(len(lines)==10 and all(len(line)==2 for line in lines) and {n for h,n in lines}==MEMBERS,'checksum coverage mismatch')
        for h,n in lines:
            require(sha(z.read(n))==h,'checksum mismatch: '+n)
        image=z.read('Image')
        identity=json.loads(z.read('temporary-boot-identity.json'))
        require(sha(image)==IMAGE_SHA==identity['image_sha256'] and len(image)==identity['image_bytes']==36108800,'Image identity mismatch')
        off=identity['linux_banner_image_offset']
        banner=identity['proc_version'].encode('ascii')+b'\n\0'
        require(off>=64 and image[off:off+len(banner)]==banner and identity['build_host']=='ace3pro-81be0c58ce45-48333241409-1','banner mismatch')
        require(z.read('kernelrelease.txt').decode().strip()==identity['kernelrelease']==RELEASE,'release mismatch')
        require(identity['flash_allowed'] is False and identity['temporary_boot_allowed'] is False,'unexpected identity gate')
        provenance=dict(l.split('=',1) for l in z.read('provenance.txt').decode().splitlines())
        require(provenance['repository_commit']==COMMIT and provenance['root']=='none','provenance mismatch')
        gates={}
        for n,k,expected in [('abi-targeted.json','symbol_gate','PASS'),('abi-targeted.json','targeted_gate','BLOCKED'),('abi-targeted.json','config_gate','BLOCKED'),('abi-regression.json','regression_gate','PASS'),('abi-layout.json','layout_gate','PASS'),('abi-layout.json','diagnostic_gate','PASS'),('module-trust.json','module_trust_gate','PASS'),('config-drift.json','config_drift_gate','PASS'),('config-drift.json','stock_scheduler_gate','BLOCKED')]:
            obj=json.loads(z.read(n))
            require(obj[k]==expected and obj['flash_allowed'] is False,'unexpected gate: '+k)
            gates[k]=expected
        require(json.loads(z.read('abi-targeted.json'))['config_issues']=={'CONFIG_HMBIRD_SCHED':{'expected':'y','actual':'n'},'CONFIG_SLIM_SCHED':{'expected':'n','actual':'y'}},'unexpected scheduler divergence')
    return stock,image,identity,gates

def make_payload(stock,image):
    require(len(stock)==201326592 and sha(stock)==STOCK_BOOT,'wrong stock boot')
    require(stock[:8]==b'ANDROID!' and struct.unpack_from('<4I',stock,8)==(35904000,0,469762474,1584) and struct.unpack_from('<I',stock,40)==(4,) and struct.unpack_from('<I',stock,1580)==(0,), 'wrong stock header')
    require(not any(stock[24:40]) and not any(stock[44:PAGE]),'unexpected stock header data')
    require(stock[-64:-60]==b'AVBf' and stock[PAGE+56:PAGE+60]==b'ARMd','stock layout mismatch')
    require(len(image)==36108800 and sha(image)==IMAGE_SHA and image[56:60]==b'ARMd','wrong Image')
    require(struct.unpack_from('<QQQ',stock,PAGE+8)[::2]==struct.unpack_from('<QQQ',image,8)[::2],'ARM64 text offset or flags mismatch')
    header=bytearray(stock[:PAGE]);struct.pack_into('<I',header,8,len(image))
    payload=bytes(header)+image+bytes((-len(image))%PAGE)
    verify_payload(payload,stock,image)
    return payload

def verify_payload(payload,stock,image):
    require(len(payload)==PAGE+((len(image)+PAGE-1)//PAGE)*PAGE,'candidate extent mismatch')
    require(payload[:8]==b'ANDROID!' and struct.unpack_from('<I',payload,8)==(len(image),),'candidate header mismatch')
    require(payload[:8]+payload[12:PAGE]==stock[:8]+stock[12:PAGE],'unexpected header change')
    require(payload[PAGE:PAGE+len(image)]==image and not any(payload[PAGE+len(image):]),'candidate kernel mismatch')
    require(payload[-64:-60]!=b'AVBf','unexpected AVB footer')

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('stock_zip',type=Path);p.add_argument('run_zip',type=Path);p.add_argument('output_zip',type=Path)
    a=p.parse_args()
    stock,image,identity,gates=read_inputs(a.stock_zip,a.run_zip)
    payload=make_payload(stock,image)
    report={'status':'OFFLINE_CANDIDATE_HOLD','model':'PJX110','firmware':'16.0.5.1301(CN01)', 'run_id':48333241409,'commit':COMMIT,'stock_boot_sha256':STOCK_BOOT,'diagnostic_zip_sha256':RUN_ZIP,'image_sha256':IMAGE_SHA,'boot_bytes':len(payload),'boot_sha256':sha(payload),'boot_header_version':4,'kernel_codec':'raw','ramdisk_bytes':0,'boot_signature_bytes':0,'avb_footer_present':False,'avb_verified':False,'root':'none','native_experiment_requested_by_header':False,'gates':gates,'temporary_boot_allowed':False,'flash_allowed':False,'identity':identity,'scope':'offline artifact only; no authorization for boot or flash'}
    readme='PJX110 16.0.5.1301(CN01) / Run26\nOFFLINE CANDIDATE — HOLD\nUnsigned Android boot v4 image; stock AVB footer not reused.\nDo not boot or flash until separate experimental authorization.\nHMBIRD/SLIM mismatch unresolved; stock-only fastboot recovery verified, candidate not tested.\nNo APatch included. No device access or partition changes.\n'
    entries={NAME:payload,'candidate-report.json':(json.dumps(report,indent=2)+'\n').encode(),'README.txt':readme.encode()}
    entries['SHA256SUMS']=''.join(sha(data)+'  '+name+'\n' for name,data in entries.items()).encode()
    with zipfile.ZipFile(a.output_zip,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for name,data in entries.items():
            info=zipfile.ZipInfo(name,date_time=(2026,12,10,0,0,0));info.compress_type=zipfile.ZIP_DEFLATED
            z.writestr(info,data,compresslevel=6)
    with zipfile.ZipFile(a.output_zip) as z:
        require(z.testzip() is None,'output ZIP CRC failure')
        for name,data in entries.items():require(z.read(name)==data,'output mismatch: '+name)
        verify_payload(z.read(NAME),stock,image)
    print(json.dumps(report,indent=2))
    print('ZIP SHA256:',sha(a.output_zip.read_bytes()))

if __name__=='__main__':
    main()
