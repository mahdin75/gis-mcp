"""Tests for storage path confinement and HTTP authentication."""

from __future__ import annotations

import os
from unittest.mock import MagicMock

import pytest
from starlette.testclient import TestClient

from gis_mcp import storage_config, storage_endpoints  # noqa: F401
from gis_mcp.http_auth import (
    build_auth_middleware,
    get_auth_token,
    get_http_host,
    is_loopback_host,
)
from gis_mcp.mcp import gis_mcp
from gis_mcp.storage.base import InvalidStoragePath, normalize_storage_path
from gis_mcp.storage.gcp import GCPStorageAdapter
from gis_mcp.storage.local import LocalStorageAdapter

INVALID_PATHS = [
    "../outside.txt",
    "..\\outside.txt",
    "nested/../../outside.txt",
    "/../outside.txt",
    "C:/outside.txt",
    "C:\\outside.txt",
    "bad\x00name",
]


@pytest.fixture
def storage(tmp_path):
    root = tmp_path / "storage"
    (tmp_path / "outside.txt").write_bytes(b"outside")
    storage_config.initialize_storage(str(root))
    yield storage_config.get_storage_adapter()
    storage_config._storage_adapter = None
    storage_config._storage_path = None


@pytest.fixture
def client(storage):
    return TestClient(gis_mcp.http_app())


@pytest.mark.parametrize("path", INVALID_PATHS)
def test_normalize_rejects_invalid_paths(path):
    with pytest.raises(InvalidStoragePath):
        normalize_storage_path(path)


@pytest.mark.parametrize(
    "path, expected",
    [
        ("", ""),
        ("/", ""),
        ("/outputs/a.txt", "outputs/a.txt"),
        ("outputs\\a.txt", "outputs/a.txt"),
        ("./outputs//a.txt", "outputs/a.txt"),
        ("outputs..v2/a..txt", "outputs..v2/a..txt"),
    ],
)
def test_normalize_keeps_valid_paths(path, expected):
    assert normalize_storage_path(path) == expected


@pytest.mark.parametrize("path", INVALID_PATHS)
def test_local_adapter_rejects_invalid_paths(storage, tmp_path, path):
    with pytest.raises(InvalidStoragePath):
        storage.read_bytes(path)
    with pytest.raises(InvalidStoragePath):
        storage.write_bytes(path, b"changed")
    with pytest.raises(InvalidStoragePath):
        storage.exists(path)
    with pytest.raises(InvalidStoragePath):
        storage.list_dir(path)
    with pytest.raises(InvalidStoragePath):
        storage.ensure_dir(path)
    assert (tmp_path / "outside.txt").read_bytes() == b"outside"


def test_local_adapter_rejects_symlink_escape(tmp_path):
    adapter = LocalStorageAdapter(tmp_path / "storage")
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    (outside / "secret.txt").write_bytes(b"secret")
    link = adapter.get_local_root() / "link"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except (OSError, NotImplementedError):
        if os.name != "nt":
            pytest.skip("Symlinks are not available")
        import _winapi

        _winapi.CreateJunction(str(outside), str(link))

    with pytest.raises(InvalidStoragePath):
        adapter.read_bytes("link/secret.txt")
    with pytest.raises(InvalidStoragePath):
        adapter.write_bytes("link/new.txt", b"x")
    assert not (outside / "new.txt").exists()
    assert adapter.list_dir("") == []


@pytest.mark.parametrize("path", INVALID_PATHS)
def test_gcp_adapter_rejects_invalid_paths(tmp_path, path):
    gcs = MagicMock()
    adapter = GCPStorageAdapter("bucket", local_cache=tmp_path / "cache", client=gcs)
    bucket = gcs.bucket.return_value

    for method in (
        adapter.read_bytes,
        adapter.exists,
        adapter.is_file,
        adapter.is_dir,
        adapter.list_dir,
        adapter.ensure_dir,
    ):
        with pytest.raises(InvalidStoragePath):
            method(path)
    with pytest.raises(InvalidStoragePath):
        adapter.write_bytes(path, b"x")

    bucket.blob.assert_not_called()
    assert not (tmp_path / "outside.txt").exists()


def test_gcp_adapter_writes_valid_path(tmp_path):
    gcs = MagicMock()
    adapter = GCPStorageAdapter(
        "bucket", prefix="data", local_cache=tmp_path / "cache", client=gcs
    )
    assert adapter.write_bytes("/outputs/a.txt", b"x") == "outputs/a.txt"
    gcs.bucket.return_value.blob.assert_called_with("data/outputs/a.txt")
    assert (tmp_path / "cache" / "outputs" / "a.txt").read_bytes() == b"x"


def test_endpoints_roundtrip(client):
    response = client.post(
        "/storage/upload",
        files={"file": ("a.txt", b"hello")},
        data={"path": "outputs/a.txt"},
    )
    assert response.status_code == 200
    assert response.json()["remote_path"] == "outputs/a.txt"

    response = client.get("/storage/download", params={"path": "outputs/a.txt"})
    assert response.status_code == 200
    assert response.content == b"hello"

    response = client.get("/storage/list", params={"path": "outputs"})
    assert response.status_code == 200
    assert [f["path"] for f in response.json()["files"]] == ["outputs/a.txt"]


def test_upload_uses_only_base_filename(client, storage):
    response = client.post(
        "/storage/upload", files={"file": ("../outside.txt", b"new")}
    )
    assert response.status_code == 200
    assert response.json()["remote_path"] == "outside.txt"
    assert storage.read_bytes("outside.txt") == b"new"


@pytest.mark.parametrize("path", ["../outside.txt", "..\\outside.txt", "C:/outside.txt"])
def test_endpoints_reject_invalid_paths(client, tmp_path, path):
    upload = client.post(
        "/storage/upload", files={"file": ("a.txt", b"changed")}, data={"path": path}
    )
    download = client.get("/storage/download", params={"path": path})
    listing = client.get("/storage/list", params={"path": path})

    assert upload.status_code == 400
    assert download.status_code == 400
    assert listing.status_code == 400
    assert (tmp_path / "outside.txt").read_bytes() == b"outside"


def test_default_host_is_loopback(monkeypatch):
    monkeypatch.delenv("GIS_MCP_HOST", raising=False)
    assert get_http_host() == "127.0.0.1"


@pytest.mark.parametrize(
    "host, expected",
    [
        ("127.0.0.1", True),
        ("localhost", True),
        ("::1", True),
        ("0.0.0.0", False),
        ("::", False),
        ("192.168.1.10", False),
        ("example.com", False),
    ],
)
def test_is_loopback_host(host, expected):
    assert is_loopback_host(host) is expected


def test_token_required_beyond_loopback(monkeypatch):
    monkeypatch.delenv("GIS_MCP_AUTH_TOKEN", raising=False)
    monkeypatch.delenv("GIS_MCP_ALLOW_UNAUTHENTICATED", raising=False)

    assert get_auth_token("127.0.0.1") is None
    with pytest.raises(ValueError, match="GIS_MCP_AUTH_TOKEN"):
        get_auth_token("0.0.0.0")

    monkeypatch.setenv("GIS_MCP_ALLOW_UNAUTHENTICATED", "1")
    assert get_auth_token("0.0.0.0") is None

    monkeypatch.setenv("GIS_MCP_AUTH_TOKEN", "secret")
    assert get_auth_token("0.0.0.0") == "secret"
    assert get_auth_token("127.0.0.1") == "secret"


@pytest.mark.parametrize("transport, mcp_path", [("http", "/mcp"), ("sse", "/sse")])
def test_bearer_token_protects_all_routes(storage, transport, mcp_path):
    app = gis_mcp.http_app(
        transport=transport, middleware=build_auth_middleware("secret")
    )
    with TestClient(app) as client:
        for path in (mcp_path, "/storage/list", "/storage/download"):
            assert client.get(path).status_code == 401
        assert client.post("/storage/upload").status_code == 401
        assert client.post(mcp_path).status_code == 401

        wrong = {"Authorization": "Bearer wrong"}
        assert client.get("/storage/list", headers=wrong).status_code == 401

        good = {"Authorization": "Bearer secret"}
        assert client.get("/storage/list", headers=good).status_code == 200
        assert client.post(mcp_path, headers=good).status_code != 401
