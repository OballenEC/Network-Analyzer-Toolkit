# src/topology_discovery.py
'''
Descubrimiento de topología vía LLDP/CDP usando Netmiko.
Requiere SSH habilitado y LLDP/CDP activo en los dispositivos.
'''
import re
from netmiko import ConnectHandler
from typing import List, Dict, Optional


def _parse_lldp_neighbors(output: str) -> List[Dict]:
    '''Parsea la salida de 'show lldp neighbors detail' (Cisco IOS).'''
    neighbors = []
    pattern = re.compile(
        r'Local Intf:\s*(\S+).*?'
        r'System Name:\s*(\S+).*?'
        r'Port id:\s*(\S+)',
        re.DOTALL
    )
    for match in pattern.finditer(output):
        neighbors.append({
            'local_interface': match.group(1),
            'remote_device': match.group(2),
            'remote_interface': match.group(3),
            'protocol': 'LLDP',
        })
    return neighbors


def _parse_cdp_neighbors(output: str) -> List[Dict]:
    '''Parsea la salida de 'show cdp neighbors detail' (Cisco IOS).'''
    neighbors = []
    pattern = re.compile(
        r'Device ID:\s*(\S+).*?'
        r'Interface:\s*(\S+),\s*Port ID \(outgoing port\):\s*(\S+)',
        re.DOTALL
    )
    for match in pattern.finditer(output):
        neighbors.append({
            'remote_device': match.group(1),
            'local_interface': match.group(2),
            'remote_interface': match.group(3),
            'protocol': 'CDP',
        })
    return neighbors


def discover_topology(devices: List[Dict], username: str, password: str,
                      enable: Optional[str] = None,
                      timeout: int = 30) -> Dict:
    '''
    Recorre una lista de dispositivos y devuelve un grafo de topología.

    Args:
        devices: [{'ip': '192.168.1.1', 'device_type': 'cisco_ios'}, ...]
        username, password: credenciales SSH
        enable: contraseña enable (opcional)
        timeout: timeout de conexión en segundos

    Returns:
        {'nodes': [...], 'edges': [...], 'errors': [...]}
    '''
    nodes = set()
    edges = []
    errors = []

    for dev in devices:
        ip = dev['ip']
        device_type = dev.get('device_type', 'cisco_ios')
        try:
            conn = ConnectHandler(
                device_type=device_type,
                host=ip,
                username=username,
                password=password,
                secret=enable or '',
                timeout=timeout,
            )
            prompt = conn.find_prompt().strip('#> ')
            nodes.add(prompt)

            lldp_output = conn.send_command('show lldp neighbors detail', read_timeout=30)
            lldp_neighbors = _parse_lldp_neighbors(lldp_output)

            cdp_neighbors = []
            if not lldp_neighbors:
                cdp_output = conn.send_command('show cdp neighbors detail', read_timeout=30)
                cdp_neighbors = _parse_cdp_neighbors(cdp_output)

            for n in (lldp_neighbors + cdp_neighbors):
                nodes.add(n['remote_device'])
                edges.append({
                    'source': prompt,
                    'target': n['remote_device'],
                    'local_interface': n['local_interface'],
                    'remote_interface': n['remote_interface'],
                    'protocol': n['protocol'],
                })

            conn.disconnect()
        except Exception as e:
            errors.append({'ip': ip, 'error': str(e)})

    seen = set()
    unique_edges = []
    for e in edges:
        key = tuple(sorted([e['source'], e['target']])) + (e['local_interface'],)
        if key not in seen:
            seen.add(key)
            unique_edges.append(e)

    return {
        'nodes': sorted(nodes),
        'edges': unique_edges,
        'errors': errors,
    }