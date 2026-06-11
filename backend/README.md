# MerqFin OPS Server Backend

本目录是 MC-OPS 运维运营服务器后端工程骨架，当前完成 P0 工程初始化阶段。

## 本地启动

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[dev]"
.\.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

## 健康检查

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/contract/v1/health
Invoke-RestMethod http://127.0.0.1:8000/admin/api/v1/health
```

所有本地路径均通过 `app.settings.Settings` 统一读取和解析，禁止在业务代码中写死本机绝对路径。
