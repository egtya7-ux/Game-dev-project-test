# SenseTree CLI Wrapper
# ======================
# Wrapper for SenseTree (Rust/Tauri app) via CLI or MCP

import asyncio
import json
import subprocess
import os
from pathlib import Path
from typing import Dict, List, Optional, Any
from dataclasses import dataclass

# Evaluated dynamically after SenseTreeCLI is defined
SENSETREE_AVAILABLE = False


@dataclass
class SenseTreeSearchResult:
    path: str
    score: float
    snippet: str
    category: Optional[str] = None
    metadata: Dict[str, Any] = None


@dataclass
class SenseTreeProposal:
    operation: str  # "move", "rename", "delete", "create_folder"
    source: str
    destination: Optional[str] = None
    reason: str = ""
    confidence: float = 0.0


class SenseTreeCLI:
    """Wrapper for SenseTree via CLI or MCP."""
    
    def __init__(self, sensetree_path: Path = None):
        self.path = sensetree_path or Path(r"G:\Games-dev\Assets\SenseTree")
        self.mcp_url = "http://localhost:8080/mcp"
        self._mcp_process = None
    
    def is_available(self) -> bool:
        """Check if a runnable SenseTree binary is installed/built."""
        local_prog = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "SenseTree" / "sensetree.exe"
        return (
            (self.path / "src-tauri" / "target" / "release" / "sensetree.exe").exists()
            or (self.path / "src-tauri" / "target" / "debug" / "sensetree.exe").exists()
            or local_prog.exists()
        )
    
    def _check_cargo(self) -> bool:
        """Check if we can build with cargo."""
        try:
            result = subprocess.run(["cargo", "--version"], capture_output=True)
            return result.returncode == 0
        except:
            return False
    
    async def build_release(self) -> bool:
        """Build SenseTree in release mode."""
        if not self._check_cargo():
            print("[ERROR] Cargo not available")
            return False
        
        print("[INFO] Building SenseTree in release mode...")
        result = subprocess.run(
            ["cargo", "build", "--release"],
            cwd=self.path / "src-tauri",
            capture_output=True,
            text=True
        )
        if result.returncode == 0:
            print("[SUCCESS] SenseTree built successfully")
            return True
        else:
            print(f"[ERROR] Build failed: {result.stderr}")
            return False
    
    async def start_mcp_server(self, port: int = 8080) -> bool:
        """Start SenseTree MCP server."""
        binary = self._get_binary()
        if not binary:
            print("[ERROR] SenseTree binary not found. Run build_release() first.")
            return False
        
        # SenseTree MCP server runs on HTTP port
        # The Tauri app exposes MCP on HTTP
        try:
            self._mcp_process = subprocess.Popen(
                [str(binary), "--mcp-server", f"--port={port}"],
                cwd=self.path / "src-tauri",
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE
            )
            # Wait for server to start
            await asyncio.sleep(2)
            return True
        except Exception as e:
            print(f"[ERROR] Failed to start MCP server: {e}")
            return False
    
    def _get_binary(self) -> Optional[Path]:
        """Get path to built binary."""
        release = self.path / "src-tauri" / "target" / "release" / "sensetree.exe"
        debug = self.path / "src-tauri" / "target" / "debug" / "sensetree.exe"
        if release.exists():
            return release
        if debug.exists():
            return debug
        return None
    
    async def search(self, query: str, folder: str = None, 
                     limit: int = 10) -> List[SenseTreeSearchResult]:
        """Search using SenseTree's hybrid search via MCP."""
        # Use MCP protocol
        import aiohttp
        
        mcp_url = "http://localhost:8080/mcp"
        
        payload = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {
                "name": "search",
                "arguments": {
                    "query": query,
                    "folder": folder,
                    "limit": limit
                }
            }
        }
        
        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(mcp_url, json=payload) as resp:
                    result = await resp.json()
                    if "result" in result:
                        return [SenseTreeSearchResult(**r) for r in result["result"]]
        except Exception as e:
            print(f"[WARN] SenseTree MCP search failed: {e}")
        
        return []
    
    async def propose_reorganization(self, folder: str) -> List[Dict]:
        """Get agentic reorganization proposals from SenseTree."""
        # Uses SenseTree's agentic AI with approval workflow
        import aiohttp
        
        mcp_url = "http://localhost:8080/mcp"
        
        payload = {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {
                "name": "propose_reorganization",
                "arguments": {
                    "folder": folder
                }
            }
        }
        
        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(mcp_url, json=payload) as resp:
                    result = await resp.json()
                    if "result" in result:
                        return result["result"]
        except Exception as e:
            print(f"[WARN] SenseTree propose_reorganization failed: {e}")
        
        return []
    
    async def index_folder(self, folder: str) -> bool:
        """Trigger SenseTree to index a folder."""
        import aiohttp
        
        mcp_url = "http://localhost:8080/mcp"
        
        payload = {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {
                "name": "index_folder",
                "arguments": {
                    "folder": folder
                }
            }
        }
        
        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(mcp_url, json=payload) as resp:
                    result = await resp.json()
                    return "result" in result
        except Exception as e:
            print(f"[WARN] SenseTree index_folder failed: {e}")
        
        return False
    
    async def get_proposals_for_folder(self, folder: str) -> List[Dict]:
        """Get reorganization proposals for a folder."""
        return await self.propose_reorganization(folder)
    
    def stop_mcp_server(self):
        """Stop MCP server if running."""
        if hasattr(self, '_mcp_process') and self._mcp_process:
            self._mcp_process.terminate()
            self._mcp_process = None


# Synchronous wrapper for non-async contexts
class SenseTreeSync:
    """Synchronous wrapper for SenseTree operations."""
    
    def __init__(self):
        self.client = SenseTreeCLI()
        self._loop = None
    
    def _run_async(self, coro):
        """Run async coroutine in sync context."""
        try:
            loop = asyncio.get_event_loop()
        except RuntimeError:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
        return loop.run_until_complete(coro)
    
    def search(self, query: str, folder: str = None, limit: int = 10) -> List[Dict]:
        """Synchronous search."""
        results = self._run_async(self.client.search(query, folder, limit))
        return [r.__dict__ for r in results]
    
    def propose_reorganization(self, folder: str) -> List[Dict]:
        """Synchronous propose reorganization."""
        return self._run_async(self.client.propose_reorganization(folder))
    
    def index_folder(self, folder: str) -> bool:
        """Synchronous index folder."""
        return self._run_async(self.client.index_folder(folder))


SENSETREE_AVAILABLE = SenseTreeCLI().is_available()


# Test CLI
if __name__ == "__main__":
    import sys
    
    if len(sys.argv) > 1:
        cmd = sys.argv[1]
        client = SenseTreeSync()
        
        if cmd == "search":
            query = sys.argv[2] if len(sys.argv) > 2 else "test"
            folder = sys.argv[3] if len(sys.argv) > 3 else None
            results = client.search(query, folder)
            for r in results:
                print(f"  {r['path']} - {r['score']:.3f} - {r.get('category', 'N/A')}")
        
        elif cmd == "propose":
            folder = sys.argv[2] if len(sys.argv) > 2 else "."
            proposals = client.propose_reorganization(folder)
            for p in proposals:
                print(f"  {p}")
        
        elif cmd == "index":
            folder = sys.argv[2] if len(sys.argv) > 2 else "."
            success = client.index_folder(folder)
            print(f"Indexing {'successful' if success else 'failed'}")
        
        elif cmd == "build":
            print("Building SenseTree...")
            asyncio.run(SenseTreeCLI().build_release())
        
        else:
            print("Usage: python sensetree_cli.py [search|propose|index|build] [args...]")