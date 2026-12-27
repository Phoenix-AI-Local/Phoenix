from flask import jsonify, request, render_template
from . import provider_manager, native_engine, fine_tuning_manager


def register_llm_api(app):
    @app.route("/llm_studio")
    def llm_studio_page():
        return render_template("llm_studio.html")

    @app.route("/metrics_view")
    @app.route("/metrics")
    def metrics_view_page():
        return render_template("metrics.html")

    @app.route("/api/metrics/llm_tools", methods=["GET"])
    def api_metrics_llm_tools():
        import json
        import os
        import re

        try:
            limit = max(5, min(int(request.args.get("limit") or 20), 100))
        except Exception:
            limit = 20

        # 1. Parse recent LLM generations from logs/llama_server.log
        root_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        log_file = os.path.join(root_dir, "logs", "llama_server.log")
        llm_runs = []
        if os.path.isfile(log_file):
            try:
                with open(log_file, "r", encoding="utf-8", errors="ignore") as f:
                    lines = f.readlines()[-2500:]

                re_prompt = re.compile(
                    r"task\s+(\d+)\s*\|\s*prompt eval time\s*=\s*([0-9.]+)\s*ms\s*/\s*(\d+)\s*tokens.*?\(\s*[0-9.]+\s*ms per token,\s*([0-9.]+)\s*tokens per second\)"
                )
                re_eval = re.compile(
                    r"task\s+(\d+)\s*\|\s*eval time\s*=\s*([0-9.]+)\s*ms\s*/\s*(\d+)\s*tokens.*?\(\s*[0-9.]+\s*ms per token,\s*([0-9.]+)\s*tokens per second\)"
                )
                re_total = re.compile(r"task\s+(\d+)\s*\|\s*total time\s*=\s*([0-9.]+)\s*ms")
                re_mtp = re.compile(
                    r"task\s+(\d+)\s*\|\s*draft acceptance\s*=\s*([0-9.]+)\s*\(\s*(\d+)\s*accepted\s*/\s*(\d+)\s*generated\)(?:,\s*mean len\s*=\s*([0-9.]+))?"
                )

                current_run = None
                for raw in lines:
                    line = raw.strip()
                    mp = re_prompt.search(line)
                    if mp:
                        if current_run and current_run.get("eval_tokens", 0) > 0:
                            llm_runs.append(current_run)
                        current_run = {
                            "task_id": int(mp.group(1)),
                            "prompt_ms": round(float(mp.group(2)), 1),
                            "prompt_tokens": int(mp.group(3)),
                            "prompt_tps": round(float(mp.group(4)), 2),
                            "eval_ms": 0.0,
                            "eval_tokens": 0,
                            "eval_tps": 0.0,
                            "total_ms": 0.0,
                            "mtp_pct": None,
                            "mtp_accepted": None,
                            "mtp_drafted": None,
                            "mtp_mean_len": None,
                        }
                        continue
                    if not current_run:
                        continue
                    me = re_eval.search(line)
                    if me and int(me.group(1)) == current_run["task_id"]:
                        current_run["eval_ms"] = round(float(me.group(2)), 1)
                        current_run["eval_tokens"] = int(me.group(3))
                        current_run["eval_tps"] = round(float(me.group(4)), 2)
                        continue
                    mt = re_total.search(line)
                    if mt and int(mt.group(1)) == current_run["task_id"]:
                        current_run["total_ms"] = round(float(mt.group(2)), 1)
                        continue
                    mm = re_mtp.search(line)
                    if mm and int(mm.group(1)) == current_run["task_id"]:
                        current_run["mtp_pct"] = round(float(mm.group(2)) * 100.0, 1)
                        current_run["mtp_accepted"] = int(mm.group(3))
                        current_run["mtp_drafted"] = int(mm.group(4))
                        current_run["mtp_mean_len"] = round(float(mm.group(5)), 2) if mm.group(5) else None
                        continue

                if current_run and current_run.get("eval_tokens", 0) > 0:
                    llm_runs.append(current_run)
            except Exception:
                pass

        recent_llm = list(reversed(llm_runs[-limit:]))
        eval_tps_vals = [r["eval_tps"] for r in recent_llm if r["eval_tps"] > 0]
        prompt_tps_vals = [r["prompt_tps"] for r in recent_llm if r["prompt_tps"] > 0]
        mtp_vals = [r["mtp_pct"] for r in recent_llm if r["mtp_pct"] is not None]
        mtp_len_vals = [r["mtp_mean_len"] for r in recent_llm if r["mtp_mean_len"] is not None]
        total_s_vals = [r["total_ms"] / 1000.0 for r in recent_llm if r["total_ms"] > 0]

        llm_summary = {
            "runs_count": len(recent_llm),
            "avg_eval_tps": round(sum(eval_tps_vals) / len(eval_tps_vals), 2) if eval_tps_vals else 0.0,
            "max_eval_tps": round(max(eval_tps_vals), 2) if eval_tps_vals else 0.0,
            "avg_prompt_tps": round(sum(prompt_tps_vals) / len(prompt_tps_vals), 2) if prompt_tps_vals else 0.0,
            "avg_mtp_pct": round(sum(mtp_vals) / len(mtp_vals), 1) if mtp_vals else None,
            "avg_mtp_mean_len": round(sum(mtp_len_vals) / len(mtp_len_vals), 2) if mtp_len_vals else None,
            "avg_total_s": round(sum(total_s_vals) / len(total_s_vals), 2) if total_s_vals else 0.0,
        }

        # 2. Aggregate Tool Performance from Governance Audit Log + live tool_registry metrics
        recent_tool_calls = []
        per_tool = {}
        try:
            from modules.observability import service as obs_service
            audits_res = obs_service.get_capability_audits(limit=200)
            ms_re = re.compile(r"\(([0-9]+(?:\.[0-9]+)?)\s*ms\)\s*$")
            for a in (audits_res.get("audits") or []):
                p = a.get("payload")
                if isinstance(p, str):
                    try:
                        p = json.loads(p)
                    except Exception:
                        p = {}
                if not isinstance(p, dict):
                    continue
                cap = str(p.get("capability_id") or "")
                if not cap.startswith("tool:"):
                    continue
                tname = cap[5:]
                reason = str(p.get("reason") or "")
                allowed = bool(p.get("allowed", True))
                risk = str(p.get("risk_category") or "low")
                m_ms = ms_re.search(reason)
                dur_ms = round(float(m_ms.group(1)), 1) if m_ms else None
                is_err = reason.startswith("tool_error")
                status_label = "DENIED" if not allowed else ("ERROR" if is_err else "OK")

                if len(recent_tool_calls) < limit:
                    recent_tool_calls.append({
                        "timestamp": a.get("created_at"),
                        "tool": tname,
                        "risk": risk,
                        "status": status_label,
                        "duration_ms": dur_ms,
                        "reason": reason,
                    })

                agg = per_tool.setdefault(tname, {
                    "tool": tname,
                    "calls": 0,
                    "ok_count": 0,
                    "error_count": 0,
                    "blocked_count": 0,
                    "durations": [],
                })
                agg["calls"] += 1
                if not allowed:
                    agg["blocked_count"] += 1
                elif is_err:
                    agg["error_count"] += 1
                else:
                    agg["ok_count"] += 1
                if dur_ms is not None:
                    agg["durations"].append(dur_ms)
        except Exception:
            pass

        per_tool_list = []
        all_durations = []
        total_calls = 0
        total_ok = 0
        for tname, agg in sorted(per_tool.items(), key=lambda kv: kv[1]["calls"], reverse=True):
            durs = agg["durations"]
            all_durations.extend(durs)
            total_calls += agg["calls"]
            total_ok += agg["ok_count"]
            per_tool_list.append({
                "tool": tname,
                "calls": agg["calls"],
                "ok_count": agg["ok_count"],
                "error_count": agg["error_count"],
                "blocked_count": agg["blocked_count"],
                "avg_ms": round(sum(durs) / len(durs), 1) if durs else None,
                "max_ms": round(max(durs), 1) if durs else None,
                "last_ms": durs[0] if durs else None,
            })

        tools_summary = {
            "total_calls": total_calls,
            "ok_rate_pct": round((total_ok / total_calls) * 100.0, 1) if total_calls else 0.0,
            "avg_duration_ms": round(sum(all_durations) / len(all_durations), 1) if all_durations else None,
            "unique_tools_used": len(per_tool_list),
        }

        return jsonify({
            "ok": True,
            "limit": limit,
            "engine": native_engine.get_native_engine_status(),
            "llm_summary": llm_summary,
            "llm_runs": recent_llm,
            "tools_summary": tools_summary,
            "per_tool": per_tool_list,
            "recent_tool_calls": recent_tool_calls,
        })

    @app.route("/api/llm/status", methods=["GET"])
    def api_llm_status():
        return jsonify(provider_manager.get_active_provider_info())

    @app.route("/api/llm/set_provider", methods=["POST"])
    def api_llm_set_provider():
        data = request.get_json(force=True) or {}
        provider = data.get("provider", "auto")
        return jsonify(provider_manager.set_active_provider(provider))

    @app.route("/api/llm/native/load", methods=["POST"])
    def api_llm_native_load():
        data = request.get_json(force=True) or {}
        model_path = data.get("model_path", "")
        return jsonify(native_engine.load_model(model_path))

    @app.route("/api/llm/native/unload", methods=["POST"])
    def api_llm_native_unload():
        return jsonify(native_engine.unload_model())

    @app.route("/api/llm/config", methods=["GET", "POST"])
    def api_llm_config():
        if request.method == "GET":
            return jsonify({
                "ok": True,
                "path": native_engine.get_llm_config_path(),
                "config": native_engine.load_llm_config(),
                "defaults": native_engine.DEFAULT_LLM_CONFIG,
            })
        data = request.get_json(force=True) or {}
        if data.get("reset"):
            saved = native_engine.save_llm_config(native_engine.DEFAULT_LLM_CONFIG)
        else:
            raw_cfg = data.get("config") if isinstance(data.get("config"), dict) else data
            saved = native_engine.save_llm_config(raw_cfg)
        reloaded = False
        if data.get("unload_server"):
            try:
                native_engine.unload_model()
                reloaded = True
            except Exception:
                pass
        return jsonify({
            "ok": True,
            "path": native_engine.get_llm_config_path(),
            "config": saved,
            "unloaded": reloaded,
        })

    @app.route("/api/llm/fine_tuning/status", methods=["GET"])
    def api_llm_fine_tuning_status():
        return jsonify(fine_tuning_manager.get_fine_tuning_status())

    @app.route("/api/llm/fine_tuning/export", methods=["POST"])
    def api_llm_fine_tuning_export():
        return jsonify(fine_tuning_manager.trigger_dataset_export())

    @app.route("/api/llm/fine_tuning/start", methods=["POST"])
    def api_llm_fine_tuning_start():
        return jsonify(fine_tuning_manager.start_training_job())

    @app.route("/api/llm/fine_tuning/download_online", methods=["POST"])
    def api_llm_fine_tuning_download_online():
        from .dataset_collector import download_online_code_dataset
        data = request.get_json(silent=True) or {}
        limit = int(data.get("limit") or 2000)
        dataset_type = str(data.get("dataset_type") or "mixed").strip()
        return jsonify(download_online_code_dataset(limit=limit, dataset_type=dataset_type))

    @app.route("/api/llm/fine_tuning/download_progress", methods=["GET"])
    def api_llm_fine_tuning_download_progress():
        from .dataset_collector import get_dataset_download_progress
        return jsonify(get_dataset_download_progress())

    @app.route("/api/llm/fine_tuning/sanitize", methods=["POST"])
    def api_llm_fine_tuning_sanitize():
        from .fine_tuning_manager import sanitize_dataset_and_get_quality
        return jsonify(sanitize_dataset_and_get_quality())



