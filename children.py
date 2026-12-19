"""Child processes end with the program even when it crashes: a Windows job object with KILL_ON_JOB_CLOSE.
Windows closes the job handle when this process exits and then terminates every process in the job.
Processes started by a child after it was bound belong to the job too."""
import ctypes,os
from ctypes import wintypes

class Basic(ctypes.Structure):
    _fields_=[('PerProcessUserTimeLimit',ctypes.c_int64),('PerJobUserTimeLimit',ctypes.c_int64),('LimitFlags',wintypes.DWORD),
        ('MinimumWorkingSetSize',ctypes.c_size_t),('MaximumWorkingSetSize',ctypes.c_size_t),('ActiveProcessLimit',wintypes.DWORD),
        ('Affinity',ctypes.c_size_t),('PriorityClass',wintypes.DWORD),('SchedulingClass',wintypes.DWORD)]

class Extended(ctypes.Structure):
    _fields_=[('BasicLimitInformation',Basic),('IoInfo',ctypes.c_uint64*6),('ProcessMemoryLimit',ctypes.c_size_t),
        ('JobMemoryLimit',ctypes.c_size_t),('PeakProcessMemoryUsed',ctypes.c_size_t),('PeakJobMemoryUsed',ctypes.c_size_t)]

KILL_ON_JOB_CLOSE=0x2000
EXTENDED_LIMIT_INFORMATION=9
_job=None

def bind(proc):
    """Ties a subprocess.Popen to the lifetime of this program. Without the job object everything still works,
    only a crash leaves the process running, so failures are ignored."""
    global _job
    if os.name!='nt':return False
    try:
        k=ctypes.WinDLL('kernel32',use_last_error=True)
        k.CreateJobObjectW.restype=wintypes.HANDLE
        k.CreateJobObjectW.argtypes=[ctypes.c_void_p,wintypes.LPCWSTR]
        k.SetInformationJobObject.argtypes=[wintypes.HANDLE,ctypes.c_int,ctypes.c_void_p,wintypes.DWORD]
        k.AssignProcessToJobObject.argtypes=[wintypes.HANDLE,wintypes.HANDLE]
        if _job is None:
            job=k.CreateJobObjectW(None,None)
            info=Extended()
            info.BasicLimitInformation.LimitFlags=KILL_ON_JOB_CLOSE
            if not job or not k.SetInformationJobObject(job,EXTENDED_LIMIT_INFORMATION,ctypes.byref(info),ctypes.sizeof(info)):
                return False
            _job=job
        return bool(k.AssignProcessToJobObject(_job,int(proc._handle)))
    except (OSError,AttributeError):
        return False
