"""Download management.

- download_manager: the central DownloadManager every operation goes through
- queue_manager: status state machine, priorities, per-queue limits
- http_engine: the asyncio HTTP/HTTPS engine running on its own thread
- segment_engine: probing, multi-connection byte-range transfer, errors
- connection_manager: shared HTTP client and per-server connection limits
- resume_manager: .fidm-part files and the state needed to resume them
- file_naming: names from URLs and Content-Disposition, duplicate handling
"""
