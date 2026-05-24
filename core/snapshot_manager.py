"""
core/snapshot_manager.py — 快照管理器
管理决策分析的快照，支持保存、加载、回滚和对比。
"""
from __future__ import annotations

import json
import logging
import sys
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional

# 确保可以导入 schema 模块
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from schema import (
    FullAnalysis,
    DecisionSnapshot,
    SnapshotDiff,
    Conflict,
)

logger = logging.getLogger(__name__)

# 快照存储目录
_SNAPSHOT_DIR = Path(__file__).resolve().parent.parent / "cache" / "snapshots"


class SnapshotManager:
    """
    快照管理器
    将完整的分析结果以 JSON 快照形式存储，支持版本管理和回滚。
    """

    def __init__(self, snapshot_dir: Optional[Path] = None) -> None:
        """
        初始化快照管理器。

        Args:
            snapshot_dir: 快照存储目录（可选，默认 cache/snapshots）
        """
        self.snapshot_dir = snapshot_dir or _SNAPSHOT_DIR
        self.snapshot_dir.mkdir(parents=True, exist_ok=True)

    def save(self, analysis: FullAnalysis) -> str:
        """
        保存分析结果为快照。

        Args:
            analysis: 完整分析结果

        Returns:
            快照 ID
        """
        snapshot_id = analysis.snapshot_id or self._generate_id()

        snapshot = DecisionSnapshot(
            snapshot_id=snapshot_id,
            timestamp=datetime.now(),
            proposal=analysis.proposal,
            role_analyses=analysis.role_analyses,
            conflict_matrix=analysis.conflict_matrix,
            discussion_plan=analysis.discussion_plan,
            consensus=analysis.consensus,
            is_modified=False,
            parent_snapshot_id=None,
        )

        file_path = self._snapshot_path(snapshot_id)
        with open(file_path, "w", encoding="utf-8") as f:
            json.dump(
                snapshot.model_dump(mode="json"),
                f,
                ensure_ascii=False,
                indent=2,
                default=str,
            )

        logger.info(f"快照已保存: {snapshot_id}")
        return snapshot_id

    def load(self, snapshot_id: str) -> DecisionSnapshot:
        """
        加载指定快照。

        Args:
            snapshot_id: 快照 ID

        Returns:
            DecisionSnapshot 对象

        Raises:
            FileNotFoundError: 快照不存在
        """
        file_path = self._snapshot_path(snapshot_id)

        if not file_path.exists():
            raise FileNotFoundError(f"快照不存在: {snapshot_id}")

        with open(file_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        snapshot = DecisionSnapshot.model_validate(data)
        logger.info(f"快照已加载: {snapshot_id}")
        return snapshot

    def rollback(self, snapshot_id: str) -> DecisionSnapshot:
        """
        回滚到指定快照。

        创建一个新快照，标记为已修改，引用原快照为父快照。

        Args:
            snapshot_id: 要回滚到的快照 ID

        Returns:
            新的 DecisionSnapshot（基于原快照，但标记为回滚后的版本）

        Raises:
            FileNotFoundError: 快照不存在
        """
        # 加载原快照
        original = self.load(snapshot_id)

        # 创建回滚快照
        rollback_id = self._generate_id()
        rollback_snapshot = DecisionSnapshot(
            snapshot_id=rollback_id,
            timestamp=datetime.now(),
            proposal=original.proposal,
            role_analyses=original.role_analyses,
            conflict_matrix=original.conflict_matrix,
            discussion_plan=original.discussion_plan,
            consensus=original.consensus,
            is_modified=True,
            parent_snapshot_id=snapshot_id,
        )

        # 保存回滚快照
        file_path = self._snapshot_path(rollback_id)
        with open(file_path, "w", encoding="utf-8") as f:
            json.dump(
                rollback_snapshot.model_dump(mode="json"),
                f,
                ensure_ascii=False,
                indent=2,
                default=str,
            )

        logger.info(f"已回滚到快照 {snapshot_id}，新快照 ID: {rollback_id}")
        return rollback_snapshot

    def compare(self, id_a: str, id_b: str) -> SnapshotDiff:
        """
        对比两个快照的差异。

        Args:
            id_a: 快照 A 的 ID
            id_b: 快照 B 的 ID

        Returns:
            SnapshotDiff 差异对象

        Raises:
            FileNotFoundError: 任一快照不存在
        """
        snapshot_a = self.load(id_a)
        snapshot_b = self.load(id_b)

        # 共识分差异
        consensus_diff = (
            snapshot_b.consensus.total_score - snapshot_a.consensus.total_score
        )

        # 立场变化
        position_changes = self._detect_position_changes(
            snapshot_a.role_analyses,
            snapshot_b.role_analyses,
        )

        # 新增和解决的冲突
        conflicts_a = {
            self._conflict_key(c): c for c in snapshot_a.conflict_matrix.conflicts
        }
        conflicts_b = {
            self._conflict_key(c): c for c in snapshot_b.conflict_matrix.conflicts
        }

        new_conflicts = [
            conflicts_b[key] for key in conflicts_b if key not in conflicts_a
        ]
        resolved_conflicts = [
            conflicts_a[key] for key in conflicts_a if key not in conflicts_b
        ]

        return SnapshotDiff(
            snapshot_a_id=id_a,
            snapshot_b_id=id_b,
            consensus_diff=consensus_diff,
            position_changes=position_changes,
            new_conflicts=new_conflicts,
            resolved_conflicts=resolved_conflicts,
        )

    def list_snapshots(self) -> list[str]:
        """
        列出所有可用的快照 ID。

        Returns:
            快照 ID 列表（按文件名排序）
        """
        snapshots = []
        for f in sorted(self.snapshot_dir.glob("*.json")):
            snapshot_id = f.stem
            snapshots.append(snapshot_id)
        return snapshots

    def get_latest_snapshot_id(self) -> Optional[str]:
        """
        获取最新的快照 ID。

        Returns:
            最新快照 ID 或 None
        """
        snapshots = self.list_snapshots()
        return snapshots[-1] if snapshots else None

    # ----------------------------------------------------------
    # 内部方法
    # ----------------------------------------------------------

    def _generate_id(self) -> str:
        """
        生成唯一的快照 ID。

        Returns:
            格式: snap_YYYYMMDD_HHMMSS_XXXX
        """
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        short_uuid = uuid.uuid4().hex[:4]
        return f"snap_{timestamp}_{short_uuid}"

    def _snapshot_path(self, snapshot_id: str) -> Path:
        """
        获取快照文件路径。

        Args:
            snapshot_id: 快照 ID

        Returns:
            文件路径
        """
        return self.snapshot_dir / f"{snapshot_id}.json"

    def _detect_position_changes(
        self,
        analyses_a: list,
        analyses_b: list,
    ) -> list[dict]:
        """
        检测两个快照之间的立场变化。

        Args:
            analyses_a: 快照 A 的角色分析列表
            analyses_b: 快照 B 的角色分析列表

        Returns:
            立场变化列表
        """
        positions_a = {ra.role_id: ra for ra in analyses_a}
        positions_b = {ra.role_id: ra for ra in analyses_b}

        changes: list[dict] = []

        for role_id in set(positions_a.keys()) | set(positions_b.keys()):
            ra_a = positions_a.get(role_id)
            ra_b = positions_b.get(role_id)

            if ra_a is None:
                changes.append({
                    "role_id": role_id,
                    "change": "新增角色",
                    "old_position": None,
                    "new_position": ra_b.position.value if ra_b else None,
                    "confidence_change": ra_b.confidence if ra_b else 0,
                })
            elif ra_b is None:
                changes.append({
                    "role_id": role_id,
                    "change": "移除角色",
                    "old_position": ra_a.position.value,
                    "new_position": None,
                    "confidence_change": -ra_a.confidence,
                })
            elif ra_a.position != ra_b.position or ra_a.confidence != ra_b.confidence:
                changes.append({
                    "role_id": role_id,
                    "change": "立场/置信度变化",
                    "old_position": ra_a.position.value,
                    "new_position": ra_b.position.value,
                    "confidence_change": ra_b.confidence - ra_a.confidence,
                })

        return changes

    def _conflict_key(self, conflict: Conflict) -> str:
        """
        生成冲突的唯一键，用于对比。

        Args:
            conflict: 冲突对象

        Returns:
            唯一键字符串
        """
        side_a_id = conflict.side_a.get("role_id", "unknown")
        side_b_id = conflict.side_b.get("role_id", "unknown")
        # 确保顺序一致
        pair = tuple(sorted([side_a_id, side_b_id]))
        return f"{pair[0]}|{pair[1]}|{conflict.dimension}"
