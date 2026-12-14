"""Normalize a short, explicitly recorded audio clip to Ogg/Opus."""
import os
import subprocess
import tempfile

MAX_RECORDING=2*1024*1024
MAX_SECONDS=120


def normalize_recording(data,mime,scanner):
    if not data or len(data)>MAX_RECORDING:
        raise ValueError("Recording size invalid")
    if mime=="audio/ogg" and data.startswith(b"OggS") and b"OpusHead" in data[:512]:
        source_format="ogg"
    elif mime=="audio/webm" and data.startswith(b"\x1a\x45\xdf\xa3"):
        source_format="matroska"
    elif mime=="audio/mp4" and len(data)>12 and data[4:8]==b"ftyp":
        source_format="mov"
    else:
        raise ValueError("Recording format invalid")
    scanner(data)
    with tempfile.TemporaryDirectory(prefix="merchant-recording-") as folder:
        source=os.path.join(folder,"source")
        target=os.path.join(folder,"clip.ogg")
        with open(source,"wb") as stream:
            stream.write(data)
        # No network, no shell, bounded duration, threads, allocation and output.
        try:
            result=subprocess.run(["ffmpeg","-nostdin","-hide_banner","-loglevel","error",
                "-max_alloc","67108864","-protocol_whitelist","file,pipe",
                "-threads","1","-f",source_format,"-i",source,"-map","0:a:0",
                "-vn","-sn","-dn","-map_metadata","-1","-t",str(MAX_SECONDS),
                "-ac","1","-ar","48000","-c:a","libopus","-b:a","24k",
                "-threads","1","-fs",str(MAX_RECORDING),"-f","ogg",target],
                stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                timeout=25,check=False)
            if result.returncode!=0:
                raise ValueError("Recording conversion failed")
            with open(target,"rb") as stream:
                converted=stream.read(MAX_RECORDING+1)
        except (OSError,subprocess.TimeoutExpired):
            raise ValueError("Recording converter unavailable")
        if not converted.startswith(b"OggS") or b"OpusHead" not in converted[:512] or len(converted)>MAX_RECORDING:
            raise ValueError("Invalid converted audio")
        return converted
