"""Windows-only keyboard integration test for the packaged VectorBench executable.

Opens a test app on an isolated port, sends keys only while its window owns the
foreground, reads resulting SimConnect telemetry, then closes the test process.
"""
import asyncio
import ctypes
from ctypes import wintypes
import socket
import subprocess
import struct
import sys

from test_server import packet, receive

user32=ctypes.WinDLL("user32")
user32.GetForegroundWindow.restype=wintypes.HWND
user32.GetAsyncKeyState.restype=ctypes.c_short
user32.GetAsyncKeyState.argtypes=(ctypes.c_int,)


async def main():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        port=sock.getsockname()[1]
    proc=subprocess.Popen([sys.argv[1],"--port",str(port)])
    try:
        async with asyncio.timeout(20):
            while True:
                try:
                    reader,writer=await asyncio.open_connection("127.0.0.1",port)
                    break
                except OSError:
                    await asyncio.sleep(.1)
            for _ in range(80):
                handles=[]
                @ctypes.WINFUNCTYPE(wintypes.BOOL,wintypes.HWND,wintypes.LPARAM)
                def callback(handle,_):
                    pid=wintypes.DWORD()
                    user32.GetWindowThreadProcessId(handle,ctypes.byref(pid))
                    title=ctypes.create_unicode_buffer(256)
                    user32.GetWindowTextW(handle,title,256)
                    if pid.value==proc.pid and user32.IsWindowVisible(handle) and "VectorBench" in title.value:
                        handles.append(handle)
                    return True
                user32.EnumWindows(callback,0)
                if handles:
                    break
                await asyncio.sleep(.1)
            assert handles,"Test window not found"
            hwnd=handles[0]
            def foreground():
                pid=wintypes.DWORD()
                user32.GetWindowThreadProcessId(user32.GetForegroundWindow(),ctypes.byref(pid))
                return pid.value==proc.pid
            for _ in range(15):
                user32.ShowWindow(hwnd,9)
                user32.SetForegroundWindow(hwnd)
                await asyncio.sleep(.15)
                if foreground():
                    break
            if not foreground():
                current=ctypes.windll.kernel32.GetCurrentThreadId()
                other=user32.GetWindowThreadProcessId(user32.GetForegroundWindow(),None)
                attached=bool(other and user32.AttachThreadInput(current,other,True))
                try:
                    user32.BringWindowToTop(hwnd)
                    user32.SetForegroundWindow(hwnd)
                    await asyncio.sleep(.3)
                finally:
                    if attached:
                        user32.AttachThreadInput(current,other,False)
            assert foreground(),"Test window did not receive focus"
            for field in (b"GROUND VELOCITY",b"PLANE HEADING DEGREES TRUE"):
                writer.write(packet(12,struct.pack("<I256s256sIfI",2,field,b"",4,0,0)))

            async def sample():
                writer.write(packet(14,struct.pack("<8I",3,2,0,1,0,0,0,0)))
                await writer.drain()
                _,body=await receive(reader)
                return struct.unpack_from("<2d",body,28)

            initial=await sample()
            print("Initial",initial,flush=True)
            async def hold(key,seconds):
                assert foreground(),"Test window lost focus"
                flag=1 if key in (0x25,0x26,0x27) else 0
                user32.keybd_event(key,0,flag,0)
                try:
                    await asyncio.sleep(.1)
                    assert user32.GetAsyncKeyState(key)&0x8000,"Windows did not register the key"
                    await asyncio.sleep(seconds)
                    return await sample()
                finally:
                    user32.keybd_event(key,0,flag|2,0)

            forward=await hold(0x26,5.2)
            print("Up held",forward,flush=True)
            assert 29.5<=forward[0]<=30.1,"Up did not reach the 30 kt taxi cap"
            left=await hold(0x25,.7)
            print("Left held",left,flush=True)
            assert abs(left[1]-forward[1])>5,"Left did not steer"
            await asyncio.sleep(.5)
            w=await hold(0x57,1.)
            print("W held",w,flush=True)
            assert w[0]>1,"W did not accelerate"
            await asyncio.sleep(2)
            stopped=await sample()
            assert stopped[0]<.1,"Release did not brake"
            writer.close()
            await writer.wait_closed()
    finally:
        proc.terminate()
        proc.wait(5)


if __name__=="__main__":
    asyncio.run(main())
