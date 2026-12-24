from typing import Any, List

SDK_VERSION: str = '0.1.0'
ABI_VERSION: int = 1
CAPABILITIES: List[str] = ['d3d9_hub', 'jass_vm_bridge', 'process_mutex']

def mmr_engine_d3d9_get_device() -> int:
    """Return active D3D9 device pointer address."""
    ...

def mmr_engine_d3d9_is_ex() -> int:
    """Return 1 when D3D9Ex device mode is active."""
    ...

def mmr_engine_d3d9_register_observer(event_mask: int, priority: int, cb: int, user_data: int) -> int:
    """Register a D3D9 frame lifecycle observer."""
    ...

def mmr_engine_d3d9_register_resource(desc: int) -> int:
    """Register a D3DPOOL_DEFAULT resource lifecycle descriptor."""
    ...

def mmr_engine_d3d9_unregister_observer(handle: int) -> int:
    """Unregister a D3D9 frame lifecycle observer."""
    ...

def mmr_engine_d3d9_unregister_resource(handle: int) -> int:
    """Unregister a managed D3D9 resource."""
    ...

def mmr_engine_get_abi_version() -> int:
    """Return engine ABI version."""
    ...

def mmr_engine_get_capabilities() -> str:
    """Return comma-separated runtime capabilities."""
    ...

def mmr_engine_get_owner_info(out_owner_kind: int, out_abi_version: int, out_pid: int) -> int:
    """Query active process owner metadata."""
    ...

def mmr_engine_get_sdk_version() -> str:
    """Return engine SDK semantic version."""
    ...

def mmr_engine_init() -> int:
    """Claim process ownership and initialize mmr_engine runtime."""
    ...

def mmr_engine_is_initialized() -> int:
    """Return 1 when mmr_engine holds active ownership."""
    ...

def mmr_engine_jass_parse_signature(sig: str, out_info: int) -> int:
    """Parse a JASS native signature descriptor."""
    ...

def mmr_engine_jass_reset_match() -> None:
    """Reset match-scoped JASS callback generation."""
    ...

def mmr_engine_shutdown() -> None:
    """Release resources and process ownership."""
    ...
