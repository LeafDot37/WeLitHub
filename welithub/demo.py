"""Public demo dataset seeder (clean open-access papers + sample highlights & MD notes)."""

from __future__ import annotations

from .db import VaultDB


def seed_demo_data(db: VaultDB, force: bool = False) -> dict[str, int]:
    """Seed 2 public open-access demo papers with highlights, margin notes, and MD summaries."""
    if not force and len(db.list_papers()) > 0:
        return {"seeded": 0}

    folders = {f["name"]: f["id"] for f in db.list_folders()}
    safety_fid = folders.get("AI Safety & Agents") or db.create_folder("AI Safety & Agents")["id"]
    bench_fid = folders.get("Benchmarks") or db.create_folder("Benchmarks")["id"]

    p1 = db.create_or_update_paper(
        title="ReAct: Synergizing Reasoning and Acting in Language Models",
        authors=["Shunyu Yao", "Jeffrey Zhao", "Dian Yu", "Nan Du", "Izhak Shafran", "Karthik Narasimhan", "Yuan Cao"],
        year="2023",
        date="2023-03-10",
        venue="ICLR 2023",
        arxiv_id="2210.03629",
        doi="10.48550/arXiv.2210.03629",
        url="https://arxiv.org/abs/2210.03629",
        abstract=(
            "We explore the use of LLMs to generate both reasoning traces and task-specific actions in an "
            "interleaved manner, allowing for greater synergy between the two."
        ),
        tags=["Demo", "Agent Architecture"],
        source="demo",
        folder_ids=[safety_fid],
        markdown_content="\n".join(
            [
                "# ReAct: Synergizing Reasoning and Acting in Language Models",
                "",
                "- **Authors**: Shunyu Yao, Jeffrey Zhao, Dian Yu, et al.",
                "- **Venue**: ICLR 2023 | **arXiv**: `2210.03629`",
                "",
                "## 1. What It Does / 项目做了什么",
                "提出 ReAct 范式，将大语言模型的内部推理（Reasoning）与外部工具/环境交互动作（Acting）交替协同。",
                "",
                "## 2. How It Works / 怎么做的",
                "通过交替生成 `Thought -> Action -> Observation` 轨迹，在推理中规划并纠正动作，在动作中检索外部事实减少幻觉。",
                "",
                "## 3. Key Innovations / 创新点是什么",
                "打通推理与行动闭环，相比纯 CoT 显著降低事实幻觉，相比纯动作策略大幅提升可解释性。",
                "",
                "## 4. Takeaways / 对我们的启发",
                "可直接在自建仓库点击左侧「拉取 PDF」一键下载 arXiv 原文，并在阅读器中划词高亮与让 AI 伴读解析。",
                "",
            ]
        ),
    )
    if p1["highlight_count"] == 0:
        db.add_highlight(
            paper_id=p1["id"],
            page=1,
            selected_text="interleaved manner, allowing for greater synergy between reasoning traces and task-specific actions",
            note_text="核心机制：Thought-Action-Observation 交替循环是现代 Agent Harness 的基础。",
            color="yellow",
            rects=[],
            author="demo",
        )

    p2 = db.create_or_update_paper(
        title="AgentDojo: A Dynamic Environment to Evaluate Prompt Injection Attacks and Defenses for LLM Agents",
        authors=["Edoardo Debenedetti", "Jie Zhang", "Mislav Balunovic", "Luca Beurer-Kellner", "Marc Fischer", "Florian Tramer"],
        year="2024",
        date="2024-06-19",
        venue="NeurIPS 2024",
        arxiv_id="2406.13352",
        doi="10.48550/arXiv.2406.13352",
        url="https://arxiv.org/abs/2406.13352",
        abstract=(
            "We introduce AgentDojo, a dynamic and extensible evaluation framework for agents that execute "
            "tools over untrusted data, featuring 97 realistic tasks and 629 security test cases."
        ),
        tags=["Demo", "Agent Security", "Benchmark"],
        source="demo",
        folder_ids=[safety_fid, bench_fid],
        markdown_content="\n".join(
            [
                "# AgentDojo: A Dynamic Environment to Evaluate Prompt Injection Attacks and Defenses for LLM Agents",
                "",
                "- **Authors**: Edoardo Debenedetti, Jie Zhang, Mislav Balunovic, et al.",
                "- **arXiv**: `2406.13352`",
                "",
                "## 1. What It Does / 项目做了什么",
                "构建面向工具调用智能体的动态提示注入攻防评测环境（97 个任务、629 个安全用例）。",
                "",
                "## 2. How It Works / 怎么做的",
                "在邮件、网银、差旅等有状态工具环境中注入不可信外部数据，同时评测良性任务完成率与抗注入安全性。",
                "",
                "## 3. Key Innovations / 创新点是什么",
                "打破静态单轮数据集限制，支持新任务、防御和自适应攻击的动态扩展评测。",
                "",
                "## 4. Takeaways / 对我们的启发",
                "提示我们必须用「效用-安全联合口径」评估智能体，而不能只看单项通过率。",
                "",
            ]
        ),
    )
    if p2["highlight_count"] == 0:
        db.add_highlight(
            paper_id=p2["id"],
            page=1,
            selected_text="an extensible environment for designing and evaluating new agent tasks, defenses, and adaptive attacks",
            note_text="旁侧笔记示例：可挂载到「AI Safety & Agents」与「Benchmarks」两个文件夹（Zotero 多分类风格）。",
            color="green",
            rects=[],
            author="demo",
        )

    # Also seed one sample pending relay task so the Relay Hub tab shows how it works immediately
    if len(db.list_relay_tasks()) == 0:
        db.create_relay_batch(
            title="示例微信转发（可删除或直接点击转发体验）",
            source_type="demo",
            raw_filename="demo_wechat_sample.txt",
            raw_text="导师 10:05\n[链接] ToolEmu: Identifying the Risks of LM Agents https://arxiv.org/abs/2309.15817",
            items=[
                {
                    "sender": "Demo Mentor",
                    "source_group": "Agent Safety Group",
                    "raw_text": "[链接] ToolEmu: Identifying the Risks of LM Agents https://arxiv.org/abs/2309.15817",
                    "candidate_title": "ToolEmu: Identifying the Risks of LM Agents with an LM-Emulated Sandbox",
                    "arxiv_id": "2309.15817",
                    "url": "https://arxiv.org/abs/2309.15817",
                    "target_ai": "ide_queue",
                    "save_target": "vault",
                    "target_folder_id": safety_fid,
                    "status": "pending",
                }
            ],
        )
    return {"seeded": 2}
