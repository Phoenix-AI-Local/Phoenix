"""Flask API routes for SQLite Memory & Interactive Memory Brain Graph."""

from __future__ import annotations

import os
import sqlite3
from flask import jsonify, request


def register_memory_api(app, *, api_bad_request, memory_system, assistant_root, logger):
    @app.route("/api/memory/set", methods=["POST"])
    def api_memory_set():
        data = request.get_json(force=True) or {}
        namespace = (data.get("namespace") or "profile").strip()
        key = (data.get("key") or "").strip()
        value = data.get("value")
        tags = data.get("tags")
        source = (data.get("source") or "manual").strip()

        if not key:
            return api_bad_request("/api/memory/set", "key is required", namespace=namespace)

        memory_system.remember(namespace=namespace, key=key, value=value, tags=tags, source=source)
        return jsonify({"ok": True})

    @app.route("/api/memory/get", methods=["GET"])
    def api_memory_get():
        namespace = (request.args.get("namespace") or "profile").strip()
        key = (request.args.get("key") or "").strip()
        if not key:
            return api_bad_request("/api/memory/get", "key is required", namespace=namespace)

        item = memory_system.recall(namespace=namespace, key=key)
        return jsonify({"ok": True, "item": item})

    @app.route("/api/memory/search", methods=["GET"])
    def api_memory_search():
        q = (request.args.get("q") or "").strip()
        namespace = (request.args.get("namespace") or "").strip() or None
        try:
            limit = int(request.args.get("limit") or 50)
        except (TypeError, ValueError):
            return api_bad_request("/api/memory/search", "limit must be an integer", limit=request.args.get("limit"))
        limit = max(1, min(limit, 500))

        if not q:
            items = memory_system.list_items(namespace=namespace, limit=min(limit, 500))
            return jsonify({"ok": True, "items": items})

        items = memory_system.search(query=q, namespace=namespace, limit=min(limit, 200))
        if len(items) < min(limit, 8):
            try:
                from modules.memory.semantic_search import rank_candidates
                pool = memory_system.list_items(namespace=namespace, limit=300) or []
                ranked = rank_candidates(
                    q,
                    pool,
                    text_fn=lambda it: str(it.get("value_parsed") or it.get("value") or ""),
                    title_fn=lambda it: str(it.get("key") or ""),
                    limit=min(limit, 50),
                    min_score=0.08,
                )
                seen = {(it.get("namespace"), it.get("key")) for it in items}
                for _sc, it in ranked:
                    ident = (it.get("namespace"), it.get("key"))
                    if ident not in seen:
                        items.append(it)
                        seen.add(ident)
            except Exception as exc:
                logger.warning("[memory-search] semantic fallback failed: %s", exc)
        return jsonify({"ok": True, "items": items})

    @app.route("/api/memory/hygiene", methods=["POST"])
    def api_memory_hygiene():
        """Cleans expired, empty, superseded, and near-duplicate memory items (0 VRAM, instant)."""
        from datetime import datetime, timezone
        from modules.memory.semantic_search import _extract_features, _cosine

        all_items = memory_system.list_items(namespace=None, limit=500) or []
        now_utc = datetime.now(timezone.utc)
        removed_expired = 0
        removed_duplicates = 0
        kept_by_ns: dict = {}

        for it in all_items:
            ns = str(it.get("namespace") or "").strip()
            key = str(it.get("key") or "").strip()
            if not ns or not key:
                continue
            tags = it.get("tags_parsed") if isinstance(it.get("tags_parsed"), dict) else {}
            status = str(tags.get("status") or "active").lower()
            val = it.get("value_parsed") if "value_parsed" in it else it.get("value")
            val_str = str(val or "").strip()

            is_dead = (not val_str) or (status in {"superseded", "invalid"})
            if not is_dead and tags.get("expires_at"):
                try:
                    exp_dt = datetime.fromisoformat(str(tags["expires_at"]).replace("Z", "+00:00"))
                    if exp_dt.tzinfo is None:
                        exp_dt = exp_dt.replace(tzinfo=timezone.utc)
                    if now_utc > exp_dt:
                        is_dead = True
                except Exception:
                    pass

            if is_dead:
                try:
                    if memory_system.forget(namespace=ns, key=key):
                        removed_expired += 1
                except Exception:
                    pass
                continue

            feats, _raw = _extract_features(f"{key} {val_str}")
            bucket = kept_by_ns.setdefault(ns, [])
            is_dup = False
            for prev_val, prev_feats in bucket:
                if val_str.lower() == prev_val.lower() or _cosine(feats, prev_feats, {}) >= 0.86:
                    is_dup = True
                    break
            if is_dup:
                try:
                    if memory_system.forget(namespace=ns, key=key):
                        removed_duplicates += 1
                except Exception:
                    pass
            else:
                bucket.append((val_str, feats))

        kept_total = sum(len(v) for v in kept_by_ns.values())
        return jsonify({
            "ok": True,
            "scanned": len(all_items),
            "removed_expired": removed_expired,
            "removed_duplicates": removed_duplicates,
            "kept": kept_total,
        })

    @app.route("/api/memory/delete", methods=["POST"])
    def api_memory_delete():
        data = request.get_json(force=True) or {}
        namespace = (data.get("namespace") or "profile").strip()
        key = (data.get("key") or "").strip()

        if not key:
            return api_bad_request("/api/memory/delete", "key is required", namespace=namespace)

        ok = memory_system.forget(namespace=namespace, key=key)
        return jsonify({"ok": True, "deleted": ok})

    @app.route("/api/brain/graph", methods=["GET"])
    def api_brain_graph():
        """Returns Phoenix's live Memory Brain as an interactive node/edge graph."""
        db_path = os.path.join(assistant_root(), "data", "phoenix.db")
        nodes = [
            {
                "id": "core",
                "label": "🔥 Phoenix",
                "group": "core",
                "radius": 24,
                "detail": "Zentrales Phoenix AI Core & Memory Brain (100% lokal).",
                "meta": "Native llama.cpp · Memory Brain",
            }
        ]
        edges = []
        stats = {"facts": 0, "decisions": 0, "multi_layer": 0, "knowledge": 0, "agents": 0}

        hubs = [
            ("hub_facts", "🧠 Fakten & Memory", "facts"),
            ("hub_decisions", "⚖️ Entscheidungen", "decisions"),
            ("hub_layers", "🗂️ Multi-Layer", "multi_layer"),
            ("hub_knowledge", "💻 Coding-Wissen", "knowledge"),
            ("hub_agents", "🤖 Sub-Agenten", "agents"),
        ]
        for hid, hlabel, hgroup in hubs:
            nodes.append({"id": hid, "label": hlabel, "group": hgroup, "radius": 15, "detail": hlabel, "meta": "Kategorie"})
            edges.append({"source": "core", "target": hid})

        builtin_agents = [
            ("agent_researcher", "researcher", "Read-only Codebase & Knowledge Recherche-Sub-Agent."),
            ("agent_coder", "coder", "Autonomer Coding- & Patch-Sub-Agent (Sandbox + Tests)."),
            ("agent_reviewer", "reviewer", "Code-Review & Verifikations-Sub-Agent."),
        ]
        for aid, alabel, adetail in builtin_agents:
            nodes.append({"id": aid, "label": alabel, "group": "agents", "radius": 9, "detail": adetail, "meta": "Built-in Sub-Agent"})
            edges.append({"source": "hub_agents", "target": aid})
            stats["agents"] += 1

        if os.path.isfile(db_path):
            try:
                conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=5)
                cur = conn.cursor()

                for row in cur.execute("SELECT id, namespace, key, value, source, updated_at FROM memory_items ORDER BY updated_at DESC LIMIT 80"):
                    rid, ns, key, val, src, ts = row
                    ns_low = str(ns or "memory").strip().lower()
                    is_dec = ns_low == "decisions"
                    nid = f"fact_{rid}"
                    short_lbl = str(key or val or "Fakt")[:32]
                    nodes.append({
                        "id": nid,
                        "label": short_lbl,
                        "group": "decisions" if is_dec else "facts",
                        "radius": 8,
                        "detail": str(val or ""),
                        "meta": f"{ns or 'memory'} · {src or 'system'} · {str(ts or '')[:16]}",
                    })
                    edges.append({"source": "hub_decisions" if is_dec else "hub_facts", "target": nid})
                    if is_dec:
                        stats["decisions"] += 1
                    else:
                        stats["facts"] += 1

                for row in cur.execute("SELECT record_id, source_agent, topic, problem, chosen_option, phase, outcome_status, created_at FROM decisions ORDER BY created_at DESC LIMIT 80"):
                    rid, src_ag, topic, prob, opt, phase, status, ts = row
                    nid = f"dec_{rid}"
                    status_line = f"{phase or 'logged'}" + (f" ({status})" if status else "")
                    nodes.append({
                        "id": nid,
                        "label": str(topic or f"Decision #{rid}")[:32],
                        "group": "decisions",
                        "radius": 7.5,
                        "detail": f"Problem: {prob or '-'}\nGewählt: {opt or '-'}\nStatus: {status_line}",
                        "meta": f"{src_ag or 'agent'} · {str(ts or '')[:16]}",
                    })
                    edges.append({"source": "hub_decisions", "target": nid})
                    stats["decisions"] += 1

                for row in cur.execute("SELECT memory_id, layer, key, content, updated_at FROM multi_layer_memory ORDER BY updated_at DESC LIMIT 40"):
                    mid, layer, key, content, ts = row
                    nid = f"mlm_{mid}"
                    nodes.append({
                        "id": nid,
                        "label": f"{layer}: {str(key or '')[:22]}",
                        "group": "multi_layer",
                        "radius": 8,
                        "detail": str(content or ""),
                        "meta": f"Layer: {layer} · {str(ts or '')[:16]}",
                    })
                    edges.append({"source": "hub_layers", "target": nid})
                    stats["multi_layer"] += 1

                total_pk = cur.execute("SELECT COUNT(*) FROM programming_knowledge").fetchone()[0]
                stats["knowledge"] = int(total_pk or 0)
                topic_hubs = {}
                for row in cur.execute("SELECT id, topic, title, content, trust_score, language FROM programming_knowledge ORDER BY trust_score DESC, id DESC LIMIT 120"):
                    kid, topic, title, content, trust, lang = row
                    tkey = str(topic or lang or "general").strip().lower()[:24] or "general"
                    thid = f"ktopic_{tkey}"
                    if thid not in topic_hubs:
                        topic_hubs[thid] = True
                        nodes.append({
                            "id": thid,
                            "label": tkey,
                            "group": "knowledge",
                            "radius": 10,
                            "detail": f"Wissens-Cluster: {tkey}",
                            "meta": "Topic-Cluster",
                        })
                        edges.append({"source": "hub_knowledge", "target": thid})
                    nid = f"know_{kid}"
                    nodes.append({
                        "id": nid,
                        "label": str(title or tkey)[:30],
                        "group": "knowledge",
                        "radius": 5.5,
                        "detail": str(content or "")[:600],
                        "meta": f"Topic: {tkey} · Trust: {trust if trust is not None else '-'}",
                    })
                    edges.append({"source": thid, "target": nid})

                conn.close()
            except Exception as exc:
                logger.warning("[brain_graph] SQLite read failed: %s", exc)

        return jsonify({"ok": True, "nodes": nodes, "edges": edges, "stats": stats})
