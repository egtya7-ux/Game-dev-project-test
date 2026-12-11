# Contorno local: o WMI deste PC trava, e o Python 3.12+ consulta o WMI em platform.system().
# Fazer a consulta falhar leva o platform ao caminho antigo (sys.getwindowsversion), que não trava.
import platform


def _sem_wmi(*args, **kwargs):
    raise OSError("WMI desligado nesta execução")


platform._wmi_query = _sem_wmi
