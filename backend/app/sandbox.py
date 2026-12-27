"""Lee los documentos en un proceso aparte, con tope de memoria y de tiempo.

Un archivo de pocos KB puede estar armado para agotar la memoria o para no terminar nunca de leerse.
Así se pierde solo ese archivo y el servidor sigue atendiendo a los demás.
"""

import ctypes
import multiprocessing
import os
import sys
from collections.abc import Callable
from multiprocessing.connection import Connection

from app.extraction import Reading, read_file
from app.pages import ExtractionError

MAX_SECONDS = 90
MAX_MEMORY_BYTES = 1024**3


def read_isolated(content: bytes, mime_type: str) -> Reading:
    return isolated(read_file, content, mime_type)


def isolated[T](read: Callable[[bytes, str], T], content: bytes, mime_type: str) -> T:
    # "spawn" arranca de cero: el proceso no hereda la memoria del servidor, donde están las claves.
    context = multiprocessing.get_context("spawn")
    receiver, sender = context.Pipe(duplex=False)
    process = context.Process(
        target=_work,
        args=(sender, read, content, mime_type, MAX_SECONDS, MAX_MEMORY_BYTES),
        daemon=True,
    )
    process.start()
    sender.close()
    try:
        if not receiver.poll(MAX_SECONDS):
            raise ExtractionError("El archivo tarda demasiado en leerse. Dividilo en partes.")
        result = receiver.recv()
    except (EOFError, OSError) as error:  # El proceso se cortó sin contestar.
        raise ExtractionError("El archivo es demasiado complejo para leerlo.") from error
    finally:
        process.kill()
        process.join()
        receiver.close()
    if isinstance(result, str):
        raise ExtractionError(result)
    return result


def _work(
    sender: Connection,
    read: Callable[[bytes, str], object],
    content: bytes,
    mime_type: str,
    max_seconds: int,
    max_memory: int,
) -> None:
    os.environ.clear()  # Ahí podrían estar las claves, y para leer un archivo no hacen falta.
    _limit_this_process(max_seconds, max_memory)
    try:
        result = read(content, mime_type)
    except ExtractionError as error:
        result = str(error)
    sender.send(result)


def _limit_this_process(max_seconds: int, max_memory: int) -> None:
    """El sistema corta el proceso si se pasa, aunque el servidor ya no esté para hacerlo."""
    if sys.platform != "win32":
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (max_memory, max_memory))
        resource.setrlimit(resource.RLIMIT_CPU, (max_seconds, max_seconds))
        return

    limits = _JobLimits()
    limits.flags = _PROCESS_TIME | _ACTIVE_PROCESSES | _PROCESS_MEMORY
    limits.process_time = max_seconds * 10_000_000  # En unidades de 100 nanosegundos.
    limits.active_processes = 1
    limits.process_memory = max_memory
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = ctypes.c_void_p
    kernel.GetCurrentProcess.restype = ctypes.c_void_p
    job = ctypes.c_void_p(kernel.CreateJobObjectW(None, None))
    this_process = ctypes.c_void_p(kernel.GetCurrentProcess())
    if not (
        kernel.SetInformationJobObject(
            job, _EXTENDED_LIMITS, ctypes.byref(limits), ctypes.sizeof(limits)
        )
        and kernel.AssignProcessToJobObject(job, this_process)
    ):
        raise ctypes.WinError(ctypes.get_last_error())


_EXTENDED_LIMITS = 9
_PROCESS_TIME, _ACTIVE_PROCESSES, _PROCESS_MEMORY = 0x2, 0x8, 0x100


class _JobLimits(ctypes.Structure):
    """JOBOBJECT_EXTENDED_LIMIT_INFORMATION, de Windows."""

    _fields_ = [
        ("process_time", ctypes.c_int64),
        ("job_time", ctypes.c_int64),
        ("flags", ctypes.c_uint32),
        ("min_working_set", ctypes.c_size_t),
        ("max_working_set", ctypes.c_size_t),
        ("active_processes", ctypes.c_uint32),
        ("affinity", ctypes.c_size_t),
        ("priority", ctypes.c_uint32),
        ("scheduling", ctypes.c_uint32),
        ("io_counters", ctypes.c_uint64 * 6),
        ("process_memory", ctypes.c_size_t),
        ("job_memory", ctypes.c_size_t),
        ("peak_process_memory", ctypes.c_size_t),
        ("peak_job_memory", ctypes.c_size_t),
    ]
