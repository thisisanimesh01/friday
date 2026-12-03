import re

import psutil


def can_handle(text):
    query = text.lower().strip().rstrip("?.!")
    return bool(re.fullmatch(
        r"(?:system status|(?:check|show|get) (?:my |the )?(?:cpu|ram|disk)(?: and (?:cpu|ram|disk))?(?: usage)?|"
        r"(?:what is (?:my |the )?)?(?:cpu|ram|disk) usage)",
        query,
    ))


def run(command):
    try:
        cpu = psutil.cpu_percent(interval=0.1)
        ram = psutil.virtual_memory()
        disk = psutil.disk_usage("/")

        used_ram_gb = (ram.total - ram.available) / (1024**3)
        total_ram_gb = ram.total / (1024**3)
        used_disk_bytes = max(0, disk.total - disk.free)
        used_disk_gb = used_disk_bytes / (1024**3)
        total_disk_gb = disk.total / (1024**3)
        disk_pct = (used_disk_bytes / disk.total * 100.0) if disk.total else 0.0

        return (
            f"System Status:\n"
            f"CPU Usage: {cpu}%\n"
            f"RAM Usage: {ram.percent}% ({used_ram_gb:.1f}GB / {total_ram_gb:.1f}GB)\n"
            f"Disk Usage: {disk_pct:.1f}% ({used_disk_gb:.1f}GB / {total_disk_gb:.1f}GB)"
        )
    except Exception as e:
        return f"Error retrieving system status: {str(e)}"
