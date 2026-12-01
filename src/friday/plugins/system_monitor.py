import re

import psutil


def can_handle(text):
    return bool(re.search(r"\b(?:system status|cpu|ram|disk)\b", text.lower()))


def run(command):
    try:
        cpu = psutil.cpu_percent(interval=0.5)
        ram = psutil.virtual_memory()
        disk = psutil.disk_usage("/")

        used_ram_gb = (ram.total - ram.available) / (1024**3)
        total_ram_gb = ram.total / (1024**3)
        used_disk_gb = disk.used / (1024**3)
        total_disk_gb = disk.total / (1024**3)

        return (
            f"System Status:\n"
            f"CPU Usage: {cpu}%\n"
            f"RAM Usage: {ram.percent}% ({used_ram_gb:.1f}GB / {total_ram_gb:.1f}GB)\n"
            f"Disk Usage: {disk.percent}% ({used_disk_gb:.1f}GB / {total_disk_gb:.1f}GB)"
        )
    except Exception as e:
        return f"Error retrieving system status: {str(e)}"
