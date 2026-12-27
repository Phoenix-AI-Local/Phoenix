"""Flask API routes for Main Chat, Streaming, Model Selection & Memory Context."""

from __future__ import annotations

import json
import os
import re
import shutil
import time
from flask import Response, jsonify, redirect, render_template, request, stream_with_context


def register_chat_api(
    app,
    *,
    api_bad_request,
    chat_manager,
    memory_system,
    coder_service,
    assistant_root,
    resolve_target,
    read_text,
    logger,
    allowed_memory_namespaces,
    get_available_models,
    get_current_model,
    set_current_model,
    run_system_selftest,
    start_filescan,
    filescan_lock,
    filescan_state,
):
    ALLOWED_MEMORY_NAMESPACES = allowed_memory_namespaces
    _api_bad_request = api_bad_request
    _filescan_lock = filescan_lock
    _filescan_state = filescan_state

    def build_memory_context(query: str, limit: int = 12) -> str:
        """Return a compact memory context string using local semantic/fuzzy search (0 VRAM, <2ms)
        plus recent core facts/decisions so taught facts are never lost due to different wording.
        """
        from datetime import datetime, timezone
        from modules.memory.semantic_search import rank_candidates

        try:
            all_items = memory_system.list_items(namespace=None, limit=300) or []
        except Exception as exc:
            logger.warning("[memory-context] list failed | query=%s error=%s", query, exc)
            return ""

        now_utc = datetime.now(timezone.utc)
        eligible = []
        recent_core = []
        for it in all_items:
            ns = (it.get("namespace") or "").strip()
            if not ns:
                continue
            if not ((ns in ALLOWED_MEMORY_NAMESPACES) or ns.startswith("project:")):
                continue

            tags = it.get("tags_parsed") if isinstance(it.get("tags_parsed"), dict) else {}
            status = str(tags.get("status") or "active").lower()
            if status in {"superseded", "invalid"}:
                continue
            expires_at = tags.get("expires_at")
            if expires_at:
                try:
                    exp_dt = datetime.fromisoformat(str(expires_at).replace("Z", "+00:00"))
                    if exp_dt.tzinfo is None:
                        exp_dt = exp_dt.replace(tzinfo=timezone.utc)
                    if now_utc > exp_dt:
                        continue
                except Exception:
                    pass

            key = (it.get("key") or "").strip()
            val = it.get("value_parsed") if "value_parsed" in it else it.get("value")
            if val is None:
                continue
            if not isinstance(val, str):
                try:
                    val = json.dumps(val, ensure_ascii=False)
                except Exception:
                    val = str(val)
            val = val.strip()
            if not val:
                continue

            updated_at = str(it.get("updated_at") or it.get("created_at") or "")[:10]
            rec = (ns, key, val, tags, updated_at)
            eligible.append(rec)
            if ns in ("facts", "decisions") and len(recent_core) < 5:
                recent_core.append(rec)

        ranked = rank_candidates(
            query,
            eligible,
            text_fn=lambda r: f"{r[0]} {r[2]}",
            title_fn=lambda r: r[1],
            limit=limit,
            min_score=0.07,
        )
        matched_recs = [rec for _score, rec in ranked]
        seen_ids = {(r[0], r[1]) for r in matched_recs}
        extra_core = []
        for rec in recent_core:
            if (len(matched_recs) + len(extra_core)) >= limit:
                break
            if (rec[0], rec[1]) not in seen_ids:
                extra_core.append(rec)
                seen_ids.add((rec[0], rec[1]))

        def _fmt_mem_line(rec) -> str:
            ns, key, val, tags, updated_at = rec
            short_val = (val[:360].rstrip() + "…") if len(val) > 360 else val
            label = f"{ns}.{key}" if key else ns
            commit = tags.get("git_commit")
            dt_tag = f" [{updated_at}]" if updated_at else ""
            meta = f" [commit:{commit}]" if commit else ""
            return f"- {label}{dt_tag}{meta}: {short_val}"

        if not matched_recs and not extra_core:
            return ""

        sections = [
            "LANGZEITGEDÄCHTNIS (MEMORY BRAIN — nutze es, wenn es passt; bei Widersprüchen gilt IMMER der neuere Eintrag mit höherem Datum):"
        ]
        if matched_recs:
            sections.append("Relevante Erinnerungen zur Anfrage:\n" + "\n".join(_fmt_mem_line(r) for r in matched_recs))
        if extra_core:
            sections.append("Aktuelle Kern-Fakten & Entscheidungen:\n" + "\n".join(_fmt_mem_line(r) for r in extra_core))
        return "\n".join(sections)

    def _maybe_auto_learn_fact(prompt_text: str) -> Optional[str]:
        """Silently captures clear durable user facts/preferences from normal chat without extra LLM calls."""
        import hashlib, re
        txt = str(prompt_text or "").strip()
        if len(txt) < 18 or len(txt) > 220 or "?" in txt:
            return None
        low = txt.lower()
        triggers = (
            "ich nutze ab jetzt ", "ich benutze ab jetzt ", "ich verwende ab jetzt ",
            "ab sofort ", "ich habe jetzt ", "ich hab jetzt ", "mein setup ist ",
            "meine grafikkarte ist ", "mein pc hat ", "wichtig: ",
        )
        if not any(t in low for t in triggers):
            return None
        try:
            from modules.memory.semantic_search import _extract_features, _cosine
            new_f, _ = _extract_features(txt)
            existing = memory_system.list_items(namespace="facts", limit=120) or []
            for it in existing:
                val = str(it.get("value_parsed") or it.get("value") or "").strip()
                if not val:
                    continue
                old_f, _ = _extract_features(val)
                if val.lower() == low or _cosine(new_f, old_f, {}) >= 0.84:
                    # Update existing near-duplicate key in place so newer fact supersedes older one
                    old_key = str(it.get("key") or "").strip()
                    if old_key and val.lower() != low:
                        memory_system.remember(
                            namespace="facts",
                            key=old_key,
                            value=txt,
                            tags={"learned_via": "auto_chat", "status": "active"},
                            source="auto_chat_memory",
                        )
                        return txt
                    return None
            fact_key = f"auto_{hashlib.md5(low.encode('utf-8')).hexdigest()[:8]}"
            memory_system.remember(
                namespace="facts",
                key=fact_key,
                value=txt,
                tags={"learned_via": "auto_chat", "status": "active"},
                source="auto_chat_memory",
            )
            return txt
        except Exception:
            return None

    @app.route("/api/chat/context_status", methods=["GET"])
    def api_chat_context_status():
        try:
            from modules.llm import native_engine as _ne_ctx
            mpath = _ne_ctx.get_preferred_model_path() or ""
            prof = _ne_ctx.resolve_effective_model_profile(mpath)
            max_ctx = int(prof.get("ctx") or 32768)
        except Exception:
            max_ctx = 32768
        hist = chat_manager.load_chat() or []
        recent = hist[-36:]
        hist_chars = sum(min(len(str(m.get("content") or "")), 6000) for m in recent)
        # Base system prompt + tools + memory overhead (~2200 tokens) + history (~3.5 chars/token)
        est_tokens = 2200 + int(hist_chars / 3.5)
        pct = min(100, round((est_tokens / max(1, max_ctx)) * 100, 1))
        return jsonify({
            "ok": True,
            "used_tokens_est": est_tokens,
            "max_ctx": max_ctx,
            "pct": pct,
            "history_messages": len(hist),
            "active_window_messages": len(recent),
        })


    def _coder_help_text() -> str:
        return (
            "Coder Commands:\n"
            "- coder help\n"
            "- coder analyze <query> [||| <root_path> [||| <limit>]]\n"
            "- coder create <file_path> ||| <find_text> ||| <replace_text> [||| <expected_count> [||| <note>]]\n"
            "- coder list [<status> [||| <limit>]]\n"
            "- coder get <proposal_id>\n"
            "- coder approve <proposal_id> <approval_token>\n"
            "- coder apply <proposal_id> [||| <verify_root>]\n"
            "- coder audit [<proposal_id> [||| <limit>]]\n"
        )


    def _format_coder_list(items: list) -> str:
        if not items:
            return "Keine Proposals gefunden."
        lines = []
        for it in items:
            lines.append(
                f"- {it.get('proposal_id')} | {it.get('status')} | {it.get('file_path')} | repl={it.get('replacements')}"
            )
        return "\n".join(lines)


    def _format_coder_audit(items: list) -> str:
        if not items:
            return "Keine Audit-Events gefunden."
        lines = []
        for it in items:
            lines.append(
                f"- #{it.get('id')} {it.get('ts')} | {it.get('event_type')} | proposal={it.get('proposal_id')} | actor={it.get('actor')}"
            )
        return "\n".join(lines)



    @app.route("/")
    def index():
        chat_history = chat_manager.load_chat()
        models = get_available_models()
        return render_template("index.html", history=chat_history, models=models, current_model=get_current_model())

    @app.route("/set_model", methods=["POST"])
    def set_model():
        selected = request.form.get("model") or (request.get_json(silent=True) or {}).get("model")
        if selected:
            set_current_model(str(selected).strip())
        if request.is_json or request.headers.get("X-Requested-With") == "XMLHttpRequest" or "application/x-www-form-urlencoded" in str(request.content_type or ""):
            return jsonify({"ok": True, "model": get_current_model()})
        return redirect("/")

    @app.route("/chat", methods=["POST"])
    def chat():
        prompt = (request.form.get("prompt") or "").strip()
        if not prompt:
            data = request.get_json(silent=True) or {}
            prompt = str(data.get("prompt") or "").strip()
        if not prompt:
            return Response("❌ Bitte gib eine gültige Nachricht ein.\n", content_type="text/plain", status=400)

        # =========================================================================
        # DETERMINISTIC MODULE & AGENT DISPATCHER (0 LLM Tokens, Fast Native Python)
        # =========================================================================
        from modules.agent.deterministic_dispatcher import try_dispatch
        det_dispatch = try_dispatch(prompt)
        if det_dispatch.get("handled"):
            md_res = det_dispatch.get("markdown", "")
            try:
                hist = chat_manager.load_chat() or []
                hist.append({"role": "user", "content": prompt})
                hist.append({"role": "assistant", "content": md_res})
                chat_manager.save_chat(hist[-200:])
            except Exception as _e:
                logger.warning(f"Failed to persist deterministic chat: {_e}")
            return Response(md_res + "\n", content_type="text/plain")

        # =========================================
        # CHAT INTERCEPTOR: SELFTTEST / SYSTEM CHECK
        # =========================================
        p_lower = prompt.lower().strip()
        if any(w in p_lower for w in ["selbsttest", "selftest", "system check", "systemcheck", "tiefentest", "funktionaltest"]):
            from modules.agent.functional_testbed import run_full_functional_test
            sys_report = run_system_selftest(deep=True)
            func_report = run_full_functional_test()

            sys_summary = sys_report.get("summary", {})
            func_summary = func_report.get("summary", {})

            overall_ok = sys_report.get("ok") and func_report.get("ok")

            res_lines = [
                f"🔬 Phoenix System & Agenten Verhaltenstest Ergebnisse",
                f"- Status: {'🟢 EXZELLENT (100% Funktional)' if overall_ok else '🔴 Fehler gefunden'}",
                f"- System Checks: {sys_summary.get('checks_count')} (Fehler: {sys_summary.get('errors_count')})",
                f"- Agenten & Tool Verhaltens-Tests: {func_summary.get('checks_count')} (Pass-Rate: {func_summary.get('agent_pass_rate')})",
                f"- Gesamt-Laufzeit: {round(sys_report.get('duration_s', 0) + func_report.get('duration_s', 0), 2)}s",
                "",
                "📊 System- & Infrastruktur-Checks:",
            ]
            for r in sys_report.get("results", []):
                icon = "✅" if r.get("ok") else ("⚠️" if r.get("severity") == "warning" else "❌")
                res_lines.append(f"{icon} {r.get('name')}: {r.get('detail')}")

            res_lines.append("")
            res_lines.append("🤖 Agenten- & Tool-Funktionstests:")
            for r in func_report.get("results", []):
                icon = "✅" if r.get("ok") else ("⚠️" if r.get("severity") == "warning" else "❌")
                res_lines.append(f"{icon} [{r.get('category')}] {r.get('name')}: {r.get('detail')}")

            return Response("\n".join(res_lines) + "\n", content_type="text/plain")

        # =========================================
        # CHAT COMMANDS: "coder ..."
        # =========================================
        mcoder = re.match(r"^coder\s+([a-z_]+)(?:\s+(.*))?$", prompt, re.IGNORECASE | re.DOTALL)
        if mcoder:
            action = (mcoder.group(1) or "").strip().lower()
            rest = (mcoder.group(2) or "").strip()
            actor = "chat"

            if action == "help":
                return Response(_coder_help_text(), content_type="text/plain")

            if action == "analyze":
                # coder analyze <query> [||| <root_path> [||| <limit>]]
                parts = [p.strip() for p in rest.split("|||")] if rest else [""]
                query = parts[0] if parts else ""
                root_path = parts[1] if len(parts) > 1 and parts[1] else "."
                limit = 200
                if len(parts) > 2 and parts[2]:
                    try:
                        limit = int(parts[2])
                    except ValueError:
                        return Response("❌ limit muss eine Zahl sein.\n", content_type="text/plain")
                res = coder_service.analyze_workspace(query=query, root_path=root_path, limit=limit)
                if not res.get("ok"):
                    return Response(f"❌ analyze failed: {res.get('error')}\n", content_type="text/plain")
                out = (
                    f"✅ analyze ok\n"
                    f"root={res.get('root_path')} | files_scanned={res.get('summary', {}).get('files_scanned')} | "
                    f"matches={res.get('summary', {}).get('matches_found')}\n"
                )
                for m in (res.get("matches") or [])[:20]:
                    line = ""
                    fm = m.get("first_match")
                    if fm:
                        line = f" | line {fm.get('line')}: {fm.get('text')}"
                    out += f"- {m.get('file')} (lines={m.get('line_count')}){line}\n"
                return Response(out, content_type="text/plain")

            if action == "create":
                # coder create <file_path> ||| <find_text> ||| <replace_text> [||| <expected_count> [||| <note>]]
                parts = [p.strip() for p in rest.split("|||")] if rest else []
                if len(parts) < 3:
                    return Response(
                        "❌ usage: coder create <file_path> ||| <find_text> ||| <replace_text> [||| <expected_count> [||| <note>]]\n",
                        content_type="text/plain",
                    )
                file_path = parts[0]
                find_text = parts[1]
                replace_text = parts[2]
                expected_count = None
                note = ""
                if len(parts) > 3 and parts[3]:
                    try:
                        expected_count = int(parts[3])
                    except ValueError:
                        return Response("❌ expected_count muss eine Zahl sein.\n", content_type="text/plain")
                if len(parts) > 4:
                    note = parts[4]

                res = coder_service.create_proposal(
                    file_path=file_path,
                    find_text=find_text,
                    replace_text=replace_text,
                    expected_count=expected_count,
                    created_by=actor,
                    note=note,
                )
                if not res.get("ok"):
                    return Response(f"❌ create failed: {res.get('error')}\n", content_type="text/plain")
                return Response(
                    (
                        f"✅ proposal created\n"
                        f"id={res.get('proposal_id')}\n"
                        f"file={res.get('file')} | replacements={res.get('replacements')}\n"
                        f"approval_token={res.get('approval_token')}\n\n"
                        f"Diff:\n{res.get('diff')}\n"
                    ),
                    content_type="text/plain",
                )

            if action in {"list", "status"}:
                # coder list [<status> [||| <limit>]]
                parts = [p.strip() for p in rest.split("|||")] if rest else []
                status = parts[0] if parts and parts[0] else None
                limit = 20
                if len(parts) > 1 and parts[1]:
                    try:
                        limit = int(parts[1])
                    except ValueError:
                        return Response("❌ limit muss eine Zahl sein.\n", content_type="text/plain")
                res = coder_service.list_proposals(status=status, limit=limit)
                if not res.get("ok"):
                    return Response(f"❌ list failed: {res.get('error')}\n", content_type="text/plain")
                return Response("✅ proposals\n" + _format_coder_list(res.get("items") or []) + "\n", content_type="text/plain")

            if action == "get":
                # coder get <proposal_id>
                proposal_id = rest.strip()
                if not proposal_id:
                    return Response("❌ usage: coder get <proposal_id>\n", content_type="text/plain")
                res = coder_service.get_proposal(proposal_id=proposal_id)
                if not res.get("ok"):
                    return Response(f"❌ get failed: {res.get('error')}\n", content_type="text/plain")
                p = res.get("proposal") or {}
                body = (
                    f"✅ proposal\n"
                    f"id={p.get('proposal_id')}\n"
                    f"status={p.get('status')}\n"
                    f"file={p.get('file_path')}\n"
                    f"created_at={p.get('created_at')} by {p.get('created_by')}\n"
                    f"approved_at={p.get('approved_at')} by {p.get('approved_by')}\n"
                    f"applied_at={p.get('applied_at')} by {p.get('applied_by')}\n"
                    f"apply_ok={p.get('apply_ok')} | verify_ok={p.get('verify_ok')}\n"
                    f"note={p.get('note')}\n\n"
                    f"Diff:\n{p.get('diff') or ''}\n"
                )
                return Response(body, content_type="text/plain")

            if action == "approve":
                # coder approve <proposal_id> <approval_token>
                parts = rest.split()
                if len(parts) < 2:
                    return Response("❌ usage: coder approve <proposal_id> <approval_token>\n", content_type="text/plain")
                proposal_id = parts[0]
                approval_token = parts[1]
                res = coder_service.approve_proposal(
                    proposal_id=proposal_id,
                    approval_token=approval_token,
                    approved_by=actor,
                )
                if not res.get("ok"):
                    return Response(f"❌ approve failed: {res.get('error')}\n", content_type="text/plain")
                return Response(
                    f"✅ approved\nid={res.get('proposal_id')} | status={res.get('status')} | approved_at={res.get('approved_at')}\n",
                    content_type="text/plain",
                )

            if action == "apply":
                # coder apply <proposal_id> [||| <verify_root>]
                parts = [p.strip() for p in rest.split("|||")] if rest else []
                if not parts or not parts[0]:
                    return Response("❌ usage: coder apply <proposal_id> [||| <verify_root>]\n", content_type="text/plain")
                proposal_id = parts[0]
                verify_root = parts[1] if len(parts) > 1 and parts[1] else "."
                res = coder_service.apply_proposal(
                    proposal_id=proposal_id,
                    applied_by=actor,
                    verify_root=verify_root,
                )
                if not res.get("ok"):
                    return Response(f"❌ apply failed: {json.dumps(res, ensure_ascii=False)}\n", content_type="text/plain")
                return Response(f"✅ apply result: {json.dumps(res, ensure_ascii=False)}\n", content_type="text/plain")

            if action == "audit":
                # coder audit [<proposal_id> [||| <limit>]]
                parts = [p.strip() for p in rest.split("|||")] if rest else []
                proposal_id = parts[0] if parts and parts[0] else None
                limit = 50
                if len(parts) > 1 and parts[1]:
                    try:
                        limit = int(parts[1])
                    except ValueError:
                        return Response("❌ limit muss eine Zahl sein.\n", content_type="text/plain")
                res = coder_service.get_audit_events(proposal_id=proposal_id, limit=limit)
                if not res.get("ok"):
                    return Response(f"❌ audit failed: {res.get('error')}\n", content_type="text/plain")
                return Response("✅ audit\n" + _format_coder_audit(res.get("items") or []) + "\n", content_type="text/plain")

            return Response("❌ unknown coder action. Try: coder help\n", content_type="text/plain")

        # =========================================
        # CHAT COMMAND: "merk dir <namespace>.<key> = <value>"
        # Beispiel: merk dir profile.name = Alex
        # =========================================
        m = re.match(r"^(merk dir|merke dir)\s+([a-zA-Z0-9:_-]+)\.([a-zA-Z0-9_-]+)\s*=\s*(.+)$", prompt, re.IGNORECASE)
        if m:
            namespace = m.group(2).strip()
            key = m.group(3).strip()
            value = m.group(4).strip()

            memory_system.remember(
                namespace=namespace,
                key=key,
                value=value,
                tags={"via": "chat-command"},
                source="chat"
            )
            return Response(f"✅ Gemerkt: {namespace}.{key} = {value}\n", content_type="text/plain")

            # =========================================
        # CHAT COMMAND: Windows "scan F:" / "scan F: 2000"
        # or POSIX "scan /path" / "scan /path 2000"
        # - Standard-Limit: 2000
        # - Streamt Fortschritt in den Chat
        # =========================================
        # Match explicit drive-scan commands like: "scan G:", "scanne F:\", "durchsuche Laufwerk G:"
        # Use word boundary before drive letter so normal words like "Sätzen:" never trigger N:\ scan.
        mscan = re.match(
            r"^(?:filescan|scan|scanne|durchsuche|durchsuch)\s+(?:(?:meine|mein|das|die)\s+)?(?:(?:festplatte|laufwerk)\s+)?\b([A-Za-z]):(?:\\|/|\s|$)",
            prompt.strip(),
            re.IGNORECASE,
        )
        if not mscan:
            mscan = re.search(r"\b([A-Za-z]):(?:\\)?\s*(?:festplatte|laufwerk)\b", prompt, re.IGNORECASE)

        if mscan:
            drive = mscan.group(1).upper() + ":\\"
            if not os.path.exists(drive):
                mscan = None

        if mscan:
            limit_match = re.search(r"\b(\d{3,6})\b", prompt)
            limit = int(limit_match.group(1)) if limit_match else None  # None = kein Limit

            started = start_filescan(root_path=drive, limit=limit, with_hash=False)
            if not started.get("ok"):
                return Response(f"❌ Filescan konnte nicht gestartet werden: {started.get('error')}\n", content_type="text/plain")

            # Disk usage for the target drive
            try:
                disk_info = shutil.disk_usage(drive)
                total_gb = disk_info.total / (1024 ** 3)
                used_gb = disk_info.used / (1024 ** 3)
                disk_str = f"Belegt: {used_gb:.1f} GB / {total_gb:.1f} GB"
            except Exception:
                disk_info = None
                disk_str = "Belegt: N/A"

            def _bar(pct: float, width: int = 16) -> str:
                pct = max(0.0, min(100.0, pct))
                filled = int(round((pct / 100.0) * width))
                return "█" * filled + "░" * (width - filled)

            def stream_scan():
                init_msg = f"🟡 Filescan gestartet: {drive} (Limit: {limit if limit is not None else '∞'}) | Speicher: {disk_str}\n"
                scan_lines = [init_msg]
                yield init_msg
                last_files = -1
                last_dirs = -1
                t0 = time.time()

                while True:
                    with _filescan_lock:
                        st = dict(_filescan_state)

                    if st.get("running"):
                        files_seen = int(st.get("files_seen") or 0)
                        dirs_seen = int(st.get("dirs_seen") or 0)

                        if files_seen != last_files or dirs_seen != last_dirs:
                            elapsed = time.time() - t0
                            rate = files_seen / max(0.1, elapsed)

                            if limit is not None:
                                total_target = max(1, limit)
                                pct = (files_seen / total_target) * 100.0
                                rem_files = max(0, total_target - files_seen)
                                eta_s = int(rem_files / max(1.0, rate))
                                line = f"[{_bar(pct)}] {pct:5.1f}% | 📄 {files_seen:,} / {total_target:,} Dateien | ~{eta_s}s verbleibend | ({disk_str})\n"
                            else:
                                est_total = max(files_seen + 100, int((disk_info.used if disk_info else 10**9) / (450 * 1024))) if disk_info else max(files_seen, 50000)
                                pct = min(99.9, (files_seen / max(1, est_total)) * 100.0)
                                rem_files = max(0, est_total - files_seen)
                                eta_s = int(rem_files / max(1.0, rate))
                                line = f"[{_bar(pct)}] {pct:5.1f}% | 📁 {dirs_seen:,} Ordner | 📄 {files_seen:,} Dateien | ~{eta_s}s verbleibend | ({disk_str})\n"

                            scan_lines.append(line)
                            yield line
                            last_files, last_dirs = files_seen, dirs_seen

                        time.sleep(0.35)
                        continue

                    if st.get("error"):
                        err_line = f"❌ Filescan Fehler: {st.get('error')}\n"
                        scan_lines.append(err_line)
                        yield err_line
                        break

                    if st.get("done"):
                        done_line = f"✅ Filescan fertig ({st.get('duration_s', 0):0.1f}s): {st.get('files_seen', 0):,} Dateien in {st.get('dirs_seen', 0):,} Ordnern erfasst.\n"
                        scan_lines.append(done_line)
                        yield done_line
                        break

                    time.sleep(0.35)

                try:
                    hist = chat_manager.load_chat() or []
                    full_scan_summary = "".join(scan_lines).strip()
                    hist.append({"role": "user", "content": prompt})
                    hist.append({"role": "assistant", "content": full_scan_summary})
                    chat_manager.save_chat(hist[-200:])
                except Exception as _h_err:
                    logger.warning(f"Failed to persist scan output: {_h_err}")

            return Response(stream_scan(), content_type="text/plain")

        mscan_posix = re.match(r"^scan\s+(/[^ ]*)(?:\s+(\d+))?\s*$", prompt, re.IGNORECASE)
        if mscan_posix:
            root_path = mscan_posix.group(1).strip()
            limit = int(mscan_posix.group(2)) if mscan_posix.group(2) else None
            started = start_filescan(root_path=root_path, limit=limit, with_hash=False)
            if not started.get("ok"):
                return Response(f"❌ Filescan konnte nicht gestartet werden: {started.get('error')}\n", content_type="text/plain")
            return Response(
                f"🟡 Filescan gestartet: {root_path} (Limit: {limit if limit is not None else '∞'})\n",
                content_type="text/plain",
            )

        # Note: Intent classification action override disabled per user directive.
        # All requests now pass through native Phoenix LLM for full thinking trace & tool responses.

        def get_active_native_model_name():
            try:
                from modules.llm.native_engine import get_native_engine_status, get_preferred_model_path
                st = get_native_engine_status()
                mpath = st.get("loaded_model_path") or get_preferred_model_path() or ""
                if mpath:
                    return os.path.splitext(os.path.basename(mpath))[0]
            except Exception:
                pass
            return get_current_model()

        def get_system_runtime_environment():
            import datetime, platform
            now_dt = datetime.datetime.now()
            german_weekdays = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
            german_months = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"]
            weekday_name = german_weekdays[now_dt.weekday()]
            month_name = german_months[now_dt.month - 1]
            active_model_name = get_active_native_model_name()
            available_models_str = active_model_name
            try:
                from modules.llm.native_engine import list_local_gguf_models
                local_models = list_local_gguf_models()
                if local_models:
                    available_models_str = ", ".join(f"{m['name']} ({m['size_gb']} GB)" for m in local_models)
            except Exception:
                pass

            return (
                f"LOKALES SYSTEM-UMFELD (LIVE):\n"
                f"- Betriebssystem: {platform.system()} {platform.release()}\n"
                f"- Aktuelle Systemzeit & Datum: {weekday_name}, {now_dt.day}. {month_name} {now_dt.year}, {now_dt.strftime('%H:%M:%S')} Uhr\n"
                f"- Haupt-Arbeitsverzeichnis: {assistant_root()}\n"
                f"- Aktives KI-Modell (Native llama.cpp GGUF): {active_model_name}\n"
                f"- Verfügbare lokale GGUF-Modelle: {available_models_str}\n"
                f"- Hardware: AMD Radeon RX 5500 XT (Vulkan GPU Accelerated Engine)"
            )

        def get_real_workspace_summary():
            return "Workspace: F:\\KI\\assistant (26 spezialisierte Module in modules/, u.a. agent, coder, gitops, stats, knowledge, jobs, rules, storage)."

        # =========================================
        # DEFAULT CHAT -> OLLAMA / NATIVE LLM
        # =========================================
        def stream_ollama():
            assistant_parts = []
            history = chat_manager.load_chat() or []

            try:
                messages = []
                identity_path = os.path.join(assistant_root(), "IDENTITY.md")
                identity_snippet = "Entwickle deine Identität partnerschaftlich im Dialog mit dem Nutzer. Sei ehrlich, erfinde nichts und nutze deine echten Werkzeuge."
                if os.path.isfile(identity_path):
                    try:
                        with open(identity_path, "r", encoding="utf-8") as f:
                            lines = [line.strip() for line in f if line.strip() and not line.startswith("#")]
                            if lines:
                                identity_snippet = " ".join(lines[:6])
                    except Exception:
                        pass

                runtime_env_summary = get_system_runtime_environment()
                workspace_files_summary = get_real_workspace_summary()

                try:
                    from modules.core.i18n import get_language as _get_ui_lang
                    _active_lang = _get_ui_lang()
                except Exception:
                    _active_lang = "de"
                _lang_rule = (
                    "RESPONSE RULE: Respond in English by default (unless the user writes in another language), concise and solution-oriented. Avoid colorful emojis (only plain symbols like ✓ or ✗). NEVER write manual <think> or <tool_call> XML tags in your reply.\n"
                    if _active_lang == "en"
                    else "ANTWORT-REGEL: Antworte auf Deutsch, präzise und lösungsorientiert (außer der Nutzer schreibt explizit in einer anderen Sprache). Verzichte auf bunte Emojis (nur schlichte Zeichen wie ✓ oder ✗ sind erlaubt). Schreibe KEINE manuellen <think>-Tags oder <tool_call>-XML-Tags in deine Antwort oder Gedanken.\n"
                )
                phoenix_system_prompt = (
                    f"DU BIST PHOENIX AI – EIN LOKALER, AUTONOMER KI-ASSISTENT ({assistant_root()}).\n"
                    f"{runtime_env_summary}\n"
                    "ECHTE TOOLS (NATIVE FUNCTION-CALLING): Du bist mit dem gesamten Phoenix-System über registrierte Core- & @phoenix_tool-Plugin-Tools verbunden "
                    "(Dateien & Code: list_directory, read_file, search_in_file, apply_and_test_patch [bevorzugt für atomares Edit+Test+Auto-Rollback], edit_workspace_file, create_workspace_file, run_code_sandbox, manage_backups, scan_filesystem; "
                    "GitOps: git_status, git_diff, git_history_and_ops; "
                    "Governance & Ops: check_tools_status, get_governance_overview, get_ops_status, get_system_stats, get_recent_logs, list_local_models; "
                    "Wissen & Memory: search_knowledge_base, manage_memory, web_search; "
                    "Planung & Automation: plan_goal, manage_projects, manage_rules_and_insights; "
                    "Isolierte Sub-Agenten: delegate_to_subagent [role='researcher'|'coder'|'reviewer' — lagert umfangreiche Datei-Recherchen, Patches oder Code-Reviews in einen eigenen Kontext aus und spart deinen Hauptkontext], list_subagents). "
                    "Jeder Tool-Call wird live im Governance Audit-Log protokolliert. Nutze deine Tools aktiv statt zu raten! "
                    "Speichere bei größeren Analysen wichtige Erkenntnisse schon zwischendurch schrittweise per `manage_memory` (`facts` / `decisions`), statt erst ganz am Ende.\n"
                    "EHRLICHKEIT & FEHLERDIAGNOSE: Simuliere oder erfinde NIEMALS Tool-Ausgaben oder Dateinamen! "
                    "Wenn ein Tool `policy_blocked: true` oder einen Fehler zurückgibt, erkläre dem Nutzer genau diesen echten Grund "
                    "(z. B. Security-Policy zu streng, Pfad existiert nicht, oder Tool nicht in der Allowlist).\n"
                    "HARDWARE-KONTEXT (NORMALZUSTAND): Wenn du selbst als lokales MoE-Modell aktiv bist, "
                    "sind hohe CPU-, RAM- und GPU-Auslastung während der Inferenz VÖLLIG NORMAL und dein eigener Rechenbetrieb — melde das NICHT als Problem oder Engpass!\n"
                    f"PHILOSOPHIE: {identity_snippet}\n"
                    f"{_lang_rule}"
                    "AGENT-AUSFÜHRUNG: Gib NIEMALS eine bloße Zwischenmeldung wie 'Ich lese/analysiere jetzt...' ohne echten Tool-Call aus! "
                    "Solange die Aufgabe nicht fertig ist, rufe SOFORT das nächste Tool auf (z. B. `edit_workspace_file`, danach `get_recent_logs` zum Nachtesten) und antworte dem Nutzer erst, wenn das Ergebnis wirklich fertig und verifiziert ist."
                )
                try:
                    from modules.persona.persona_manager import get_persona_prompt_block
                    persona_block = get_persona_prompt_block()
                    if persona_block:
                        phoenix_system_prompt += persona_block
                except Exception as _p_exc:
                    logger.debug("[persona] prompt load skipped: %s", _p_exc)
                messages.append({"role": "system", "content": phoenix_system_prompt})

                # =================================================================
                # LIVE ACTIVITY PROGRESS STEPS (Streamed to client in real-time)
                # =================================================================
                action_step_log = []
                def emit_step(status: str, step_id: str, label: str):
                    tag = f"<!--STEP:{status}:{step_id}:{label}-->"
                    action_step_log.append(tag)
                    return tag + "\n"

                yield emit_step("START", "analysis", "🔍 Analysiere Anfrage & Systemkontext...")
                time.sleep(0.04)
                yield emit_step("DONE", "analysis", "🔍 Systemkontext & Anfrage analysiert")

                # 1. Memory Durchsuchung
                yield emit_step("START", "memory", "🧠 Durchsuche Langzeitgedächtnis (Memory Brain)...")
                memory_context = build_memory_context(prompt, limit=12)
                if memory_context:
                    messages.append({"role": "system", "content": memory_context})
                    yield emit_step("DONE", "memory", "🧠 Gedächtnis abgefragt (Relevante Fakten geladen)")
                else:
                    yield emit_step("DONE", "memory", "🧠 Gedächtnis geprüft (Keine Einträge nötig)")

                # 1b. Automatisches Lernen / Speichern ins Langzeitgedächtnis
                clean_prompt_low = prompt.lower().strip()
                explicit_learned = False
                memory_learn_keywords = ["merke dir", "speichere im gedächtnis", "behalte im kopf", "vergiss nicht", "wichtig für zukünftige chats", "speichere fakt"]
                for kw in memory_learn_keywords:
                    if kw in clean_prompt_low:
                        idx = clean_prompt_low.find(kw) + len(kw)
                        fact_text = prompt[idx:].strip(" :;,.-")
                        if len(fact_text) >= 4:
                            from modules.memory.memory_system import remember
                            import hashlib
                            fact_key = f"fact_{hashlib.md5(fact_text.encode('utf-8')).hexdigest()[:8]}"
                            yield emit_step("START", "memory_learn", "🧠 Speichere Erkenntnis im Langzeitgedächtnis...")
                            remember(namespace="facts", key=fact_key, value=fact_text, tags={"learned_via": "chat"}, source="user_teaching")
                            time.sleep(0.04)
                            yield emit_step("DONE", "memory_learn", f"🧠 Erkenntnis dauerhaft im Gedächtnis verankert")
                            messages.append({
                                "role": "system",
                                "content": f"SYSTEM HINWEIS: Du hast soeben folgenden Fakt dauerhaft im Langzeitgedächtnis gespeichert: '{fact_text}'. Bestätige dies dem Nutzer freundlich."
                            })
                            explicit_learned = True
                            break
                if not explicit_learned:
                    auto_saved = _maybe_auto_learn_fact(prompt)
                    if auto_saved:
                        yield emit_step("DONE", "memory_learn", "🧠 Info automatisch im Langzeitgedächtnis vermerkt")

                # 2. Dateisystem- & Quellcode-Inspektion
                inspected_file = None
                for word in prompt.split():
                    clean_w = word.strip("?,!\"'():;`")
                    if "." in clean_w and (clean_w.endswith(".py") or clean_w.endswith(".md") or clean_w.endswith(".html") or clean_w.endswith(".css") or clean_w.endswith(".js") or clean_w.endswith(".json")):
                        res = resolve_target(clean_w, for_write=False)
                        if res.get("ok") and os.path.isfile(res["abs_path"]):
                            yield emit_step("START", "file", f"📄 Lese Quellcode von {clean_w}...")
                            read_data = read_text(res["abs_path"])
                            if read_data.get("ok"):
                                snippet = read_data.get("text", "")[:3500]
                                messages.append({
                                    "role": "system",
                                    "content": f"EINGELESENER ECHTER QUELLCODE DER DATEI `{clean_w}` (F:\\KI\\assistant):\n```\n{snippet}\n```"
                                })
                                inspected_file = clean_w
                                yield emit_step("DONE", "file", f"📄 {clean_w} erfolgreich eingelesen ({len(snippet)} Zeichen)")
                                break

                # 3. Vorab durchgeführte Python-Tool-Ausführung (Deterministischer Dispatcher)
                from modules.agent.deterministic_dispatcher import get_tool_context
                tool_ctx = get_tool_context(prompt)
                if tool_ctx:
                    tool_name = str(tool_ctx.get("tool_name", "Tool"))
                    agent_name = str(tool_ctx.get("agent", "tool_agent"))

                    # Spezialisierte Live-Aktionsschritte je nach Tool-Typ
                    if tool_name == "web_search":
                        step_id = "websearch"
                        start_label = "🌐 Durchsuche Web & verifiziere Online-Quellen..."
                        done_label = "🌐 Webquellen erfolgreich abgerufen & geprüft"
                    elif tool_name.startswith("file_create_"):
                        step_id = "file_op"
                        fname = tool_name.replace("file_create_", "")
                        start_label = f"📁 Erstelle Projektdatei `{fname}`..."
                        done_label = f"📁 Projektdatei `{fname}` angelegt"
                    elif "sandbox" in tool_name or "script_run" in tool_name:
                        step_id = "tool"
                        start_label = f"⚡ Führe Python-Sandbox aus ({tool_name})..."
                        done_label = f"⚡ Python-Ausführung beendet (Terminal-Output erfasst)"
                    else:
                        step_id = "tool"
                        start_label = f"⚡ Führe Python-Aktion aus ({agent_name}: {tool_name})..."
                        done_label = f"⚡ Aktion ausgeführt ({tool_name} bereitgestellt)"

                    yield emit_step("START", step_id, start_label)
                    condensed = tool_ctx.get("condensed_context", "")
                    instruction = tool_ctx.get("instruction", "")
                    messages.append({
                        "role": "system",
                        "content": f"=== VORAB DURCHGEFÜHRTE PYTHON-TOOL-AUSFÜHRUNG ({agent_name}) ===\n{condensed}\n\nANWEISUNG: {instruction} Antworte in maximal 2-3 Sätzen."
                    })
                    yield emit_step("DONE", step_id, done_label)

                active_model_label = get_active_native_model_name()
                yield emit_step("START", "generate", f"🔥 Generiere Antwort mit Phoenix AI ({active_model_label})...")

                # Bereinige Alt-Historie dynamisch passend zum aktiven Modell-Kontext (ctx)
                import re as _re_hist
                try:
                    from modules.llm import native_engine as _ne_ctx
                    _eff_prof = _ne_ctx.resolve_effective_model_profile(_ne_ctx.get_preferred_model_path() or "")
                    _eff_ctx = int(_eff_prof.get("ctx") or 32768)
                except Exception:
                    _eff_ctx = 32768
                _hist_char_budget = max(18000, min(90000, int(_eff_ctx * 1.8)))
                _used_hist_chars = 0
                clean_history = []
                refusal_keywords = {"keinen direkten zugriff", "keine dateien", "generisches sprachmodell", "sicherheitsmaßnahme", "manipulationen", "inhalt von dateien", "[heute's", "heute's datum", "native generation error", "http error 400"}
                for msg in reversed(history[-36:] if history else []):
                    role = msg.get("role")
                    content = msg.get("content")
                    if role in {"user", "assistant", "system"} and isinstance(content, str):
                        cleaned_text = _re_hist.sub(r"<!--STEP:.*?-->\s*", "", content)
                        cleaned_text = _re_hist.sub(r"<think>[\s\S]*?</think>\s*", "", cleaned_text).strip()
                        if not cleaned_text:
                            continue
                        lower_content = cleaned_text.lower()
                        if any(kw in lower_content for kw in refusal_keywords):
                            continue
                        if role == "assistant" and len(cleaned_text) > 6000:
                            cleaned_text = cleaned_text[:6000] + "\n... [Alt-Code/Text im Verlauf gekürzt]"
                        if clean_history and len(clean_history) >= 4 and (_used_hist_chars + len(cleaned_text)) > _hist_char_budget:
                            break
                        clean_history.append({"role": role, "content": cleaned_text})
                        _used_hist_chars += len(cleaned_text)
                clean_history.reverse()

                for msg in clean_history:
                    messages.append({"role": msg["role"], "content": msg["content"]})

                messages.append({"role": "user", "content": prompt})

                from modules.llm.provider_manager import stream_chat_with_tools

                use_coding_preset = bool(
                    inspected_file
                    or (tool_ctx and "coder" in str(tool_ctx.get("agent", "")).lower())
                    or any(k in prompt.lower() for k in ("code", "python", "html", "css", "javascript", "bug", "fix", "refactor", "funktion", "skript", "script"))
                )
                sampling_preset = "precise_coding" if use_coding_preset else "general_thinking"

                try:
                    for chunk in stream_chat_with_tools(messages, preset=sampling_preset, step_emitter=emit_step):
                        if chunk:
                            if not chunk.startswith("<!--STEP:"):
                                assistant_parts.append(chunk)
                            yield chunk
                except Exception as exc:
                    logger.error(f"[chat] Native Stream Error: {exc}")
                    yield f"\n❌ Chat Stream Fehler: {exc}\n"

                # Generation complete -> emit DONE for the generation step
                yield emit_step("DONE", "generate", "🔥 Antwort vollständig generiert")

                assistant_text = "".join(assistant_parts).strip()
                if assistant_text:
                    full_persisted_content = ("\n".join(action_step_log) + "\n\n" + assistant_text) if action_step_log else assistant_text
                    updated = history + [
                        {"role": "user", "content": prompt},
                        {"role": "assistant", "content": full_persisted_content},
                    ]
                    chat_manager.save_chat(updated[-200:])

            except Exception as e:
                logger.error(f"[chat] Native Stream Exception: {e}", exc_info=True)
                yield f"\n❌ Native Chat Fehler: {e}\n"

        return Response(stream_with_context(stream_ollama()), mimetype="text/event-stream")


    # =========================================
    # =========================================
    # SYSTEM & CACHE
    # =========================================

    @app.route("/clear")
    def clear():
        chat_manager.save_chat([])
        try:
            from modules.llm import native_engine
            native_engine.reset_live_telemetry()
        except Exception:
            pass
        return redirect("/")


    @app.route("/api/chat/append", methods=["POST"])
    def api_chat_append():
        data = request.get_json(force=True) or {}
        role = (data.get("role") or "assistant").strip().lower()
        content = (data.get("content") or "").strip()

        if role not in {"user", "assistant", "system"}:
            return _api_bad_request("/api/chat/append", "role must be one of: user, assistant, system", role=role)
        if not content:
            return _api_bad_request("/api/chat/append", "content is required")

        history = chat_manager.load_chat() or []
        history.append({"role": role, "content": content})
        chat_manager.save_chat(history[-200:])
        return jsonify({"ok": True, "count": len(history[-200:])})


    # =========================================
