"""Regression tests for the StudioMusic Sales Agent validation and delivery guards."""
import ast
import pathlib
import sys
import unittest

BACKEND = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from sales_agent import LeadCreate, CampaignCreate, DeliveryReview, build_sales_agent_router  # noqa: E402
from pydantic import ValidationError  # noqa: E402
from sales_contact_enrichment import _clean_email, _clean_phone, _valid_contact_page  # noqa: E402


class SalesAgentModelTests(unittest.TestCase):
    def test_valid_angola_lead(self):
        lead = LeadCreate(name="Artista Teste", email="artista@example.com")
        self.assertEqual(lead.market, "angola")
        self.assertEqual(lead.consent_status, "unknown")

    def test_invalid_email_is_rejected(self):
        with self.assertRaises(ValidationError):
            LeadCreate(name="Artista Teste", email="email-invalido")

    def test_opt_out_is_representable(self):
        lead = LeadCreate(
            name="Contacto", email="contacto@example.com",
            consent_status="opted_out"
        )
        self.assertEqual(lead.consent_status, "opted_out")

    def test_campaign_defaults_to_both_markets_and_draft_fields(self):
        campaign = CampaignCreate(name="Campanha de teste")
        self.assertEqual(campaign.market, "both")
        self.assertEqual(campaign.segment, "all")
        self.assertEqual(campaign.language, "pt")

    def test_invalid_campaign_market_is_rejected(self):
        with self.assertRaises(ValidationError):
            CampaignCreate(name="Campanha de teste", market="unknown")


class SalesAgentDeliveryGuardTests(unittest.TestCase):
    def test_send_endpoint_requires_configured_provider_and_approved_campaign(self):
        source = (BACKEND / "sales_agent.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        send_function = None
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == "send_campaign":
                send_function = node
                break
        self.assertIsNotNone(send_function)
        body = ast.get_source_segment(source, send_function)
        self.assertIn('if not provider:', body)
        self.assertIn('_brevo_configured()', body)
        self.assertIn('campaign["status"] != "approved"', body)

    def test_send_endpoint_locks_campaign_and_rechecks_each_lead(self):
        source = (BACKEND / "sales_agent.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        send_function = next(
            node for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef) and node.name == "send_campaign"
        )
        body = ast.get_source_segment(source, send_function)
        self.assertIn('WHERE id=? FOR UPDATE', body)
        self.assertIn("sales_campaign_deliveries", body)
        self.assertIn("ON CONFLICT (campaign_id,lead_id) DO NOTHING", body)
        self.assertIn("SET status='sending'", body)
        self.assertIn('delivery_status = "unknown"', body)
        self.assertIn("reenvio automático bloqueado", body)
        self.assertIn("status='pending'", body)
        self.assertIn('"uncertain": uncertain', body)
        self.assertIn("SET status='failed'", body)
        self.assertIn("SET status='unknown'", body)
        self.assertIn("campaign_send_interrupted", body)

    def test_delivery_audit_endpoint_is_admin_only_and_filters_states(self):
        source = (BACKEND / "sales_agent.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        audit = next(
            node for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef) and node.name == "list_deliveries"
        )
        body = ast.get_source_segment(source, audit)
        self.assertIn('allowed = {"all", "pending", "sending", "sent", "failed", "unknown", "skipped"}', body)
        self.assertIn("Depends(admin_user)", body)
        self.assertIn("sales_campaign_deliveries", body)
        self.assertIn("lead_email", body)
        self.assertIn('"totals": totals', body)

    def test_manual_delivery_review_requires_reason_and_safe_states(self):
        source = (BACKEND / "sales_agent.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        review = next(
            node for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef) and node.name == "review_delivery"
        )
        body = ast.get_source_segment(source, review)
        self.assertIn('Depends(admin_user)', body)
        self.assertIn('current_status == "pending"', body)
        self.assertIn('data.outcome != "failed"', body)
        self.assertIn('current_status != "unknown"', body)
        self.assertIn("data.reason.strip()", body)
        self.assertIn("delivery_manually_reviewed", body)
        self.assertIn("UPDATE sales_campaign_deliveries", body)

    def test_delivery_schema_has_unique_campaign_lead_and_uncertain_state(self):
        source = (BACKEND / "sales_agent.py").read_text(encoding="utf-8")
        self.assertIn("UNIQUE (campaign_id, lead_id)", source)
        self.assertIn("'pending','sending','sent','failed','unknown','skipped'", source)

    def test_send_query_allows_confirmed_consent_or_current_legal_b2b_review(self):
        source = (BACKEND / "sales_agent.py").read_text(encoding="utf-8")
        self.assertIn("consent_status<>'opted_out'", source)
        self.assertIn("legal_review_status='eligible'", source)
        self.assertIn("legal_review_expires_at>NOW()", source)
        self.assertIn('"do_not_contact=FALSE"', source)
        self.assertIn('"status<>\'disqualified\'"', source)
        self.assertIn("l.consent_status<>'opted_out'", source)
        self.assertIn("l.legal_review_status='eligible'", source)


class FakeCursor:
    def __init__(self, row=None):
        self.row = row

    def fetchone(self):
        return self.row


class FakeConnection:
    def __init__(self, delivery_status="unknown"):
        self.delivery_status = delivery_status
        self.statements = []
        self.committed = False

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def execute(self, sql, params=None):
        self.statements.append((sql, params))
        if "SELECT id, campaign_id, lead_id, status" in sql:
            if self.delivery_status is None:
                return FakeCursor(None)
            return FakeCursor({
                "id": 41, "campaign_id": 7, "lead_id": 9,
                "status": self.delivery_status
            })
        if "UPDATE sales_campaign_deliveries" in sql:
            return FakeCursor({"id": 41})
        return FakeCursor()

    def commit(self):
        self.committed = True


class SalesAgentDeliveryRouteTests(unittest.TestCase):
    def make_review_endpoint(self, connection):
        router = build_sales_agent_router(
            lambda: connection,
            lambda: {"id": 1, "is_admin": True},
            lambda: {"id": 1, "is_admin": True},
        )
        route = next(
            item for item in router.routes
            if getattr(item, "path", "").endswith("/deliveries/{delivery_id}/review")
        )
        return route.endpoint

    def test_review_route_records_confirmed_outcome_and_audit(self):
        connection = FakeConnection("unknown")
        endpoint = self.make_review_endpoint(connection)
        result = endpoint(
            41,
            DeliveryReview(outcome="sent", reason="Confirmei no registo do servidor."),
            admin={"id": 1},
        )
        self.assertEqual(result["status"], "sent")
        self.assertTrue(connection.committed)
        sql = " ".join(statement for statement, _ in connection.statements)
        self.assertIn("FOR UPDATE", sql)
        self.assertIn("WHERE id=? AND status=?", sql)
        update_params = [params for statement, params in connection.statements
                         if "UPDATE sales_campaign_deliveries" in statement]
        self.assertEqual(update_params[0][-1], "unknown")
        audit_params = [params for statement, params in connection.statements
                        if "INSERT INTO sales_agent_events" in statement]
        self.assertEqual(len(audit_params), 1)
        self.assertIn("delivery_manually_reviewed", audit_params[0])

    def test_review_route_rejects_active_or_resolved_delivery(self):
        from fastapi import HTTPException

        for state in ("sending", "sent", "failed", "skipped"):
            connection = FakeConnection(state)
            endpoint = self.make_review_endpoint(connection)
            with self.subTest(state=state):
                with self.assertRaises(HTTPException) as raised:
                    endpoint(
                        41,
                        DeliveryReview(outcome="failed", reason="Verificação manual concluída."),
                        admin={"id": 1},
                    )
                self.assertEqual(raised.exception.status_code, 409)
                self.assertFalse(connection.committed)

        connection = FakeConnection("pending")
        endpoint = self.make_review_endpoint(connection)
        with self.assertRaises(HTTPException) as raised:
            endpoint(
                41,
                DeliveryReview(outcome="sent", reason="Não existe confirmação de envio."),
                admin={"id": 1},
            )
        self.assertEqual(raised.exception.status_code, 409)
        self.assertFalse(connection.committed)

    def test_pending_delivery_can_only_be_closed_as_failed_and_is_audited(self):
        connection = FakeConnection("pending")
        endpoint = self.make_review_endpoint(connection)
        result = endpoint(
            41,
            DeliveryReview(outcome="failed", reason="Confirmei que o envio não começou."),
            admin={"id": 1},
        )
        self.assertEqual(result["status"], "failed")
        self.assertTrue(connection.committed)
        update_params = [params for statement, params in connection.statements
                         if "UPDATE sales_campaign_deliveries" in statement]
        self.assertEqual(update_params[0][0], "failed")
        self.assertEqual(update_params[0][-1], "pending")
        audit_params = [params for statement, params in connection.statements
                        if "INSERT INTO sales_agent_events" in statement]
        self.assertEqual(len(audit_params), 1)
        self.assertIn("delivery_manually_reviewed", audit_params[0])

    def test_review_route_returns_not_found_for_missing_delivery(self):
        from fastapi import HTTPException

        connection = FakeConnection(None)
        endpoint = self.make_review_endpoint(connection)
        with self.assertRaises(HTTPException) as raised:
            endpoint(
                999,
                DeliveryReview(outcome="failed", reason="Verificação manual concluída."),
                admin={"id": 1},
            )
        self.assertEqual(raised.exception.status_code, 404)
        self.assertFalse(connection.committed)

    def test_delivery_review_model_rejects_unsafe_values(self):
        for outcome, reason in (
            ("pending", "Tentativa inválida."),
            ("sent", "curto"),
            ("failed", "x" * 1001),
        ):
            with self.subTest(outcome=outcome, reason_length=len(reason)):
                with self.assertRaises(ValidationError):
                    DeliveryReview(outcome=outcome, reason=reason)


class ProspectApprovalFakeCursor:
    def __init__(self, row=None):
        self.row = row
        self.lastrowid = row.get("id") if isinstance(row, dict) else None

    def fetchone(self):
        return self.row


class ProspectApprovalFakeConnection:
    def __init__(self):
        self.prospect = {
            "id": 5, "name": "Estúdio Exemplo", "segment": "studio",
            "country": "Angola", "website": "https://example.org",
            "source_url": "https://example.org/contactos",
            "summary": "Estúdio de gravação", "profile_type": "organization",
            "lead_id": None,
        }
        self.lead_insert_params = []
        self.events = []
        self.committed = False

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def execute(self, sql, params=None):
        if "SELECT * FROM sales_prospects" in sql:
            return ProspectApprovalFakeCursor(dict(self.prospect))
        if "INSERT INTO sales_leads" in sql:
            self.lead_insert_params.append((sql, params))
            return ProspectApprovalFakeCursor({"id": 77})
        if "UPDATE sales_prospects SET lead_id=?" in sql:
            self.prospect["lead_id"] = params[0]
            return ProspectApprovalFakeCursor()
        if "UPDATE sales_prospects SET status=?" in sql:
            self.prospect["status"] = params[0]
            return ProspectApprovalFakeCursor()
        if "INSERT INTO sales_agent_events" in sql:
            self.events.append(params)
            return ProspectApprovalFakeCursor()
        raise AssertionError("SQL inesperado no teste: " + sql)

    def commit(self):
        self.committed = True


class ProspectApprovalFunctionalRouteTests(unittest.TestCase):
    def make_endpoint(self, connection):
        router = build_sales_agent_router(
            lambda: connection,
            lambda: {"id": 1, "is_admin": True},
            lambda: {"id": 1, "is_admin": True},
        )
        route = next(
            item for item in router.routes
            if getattr(item, "path", "").endswith("/prospecting/{prospect_id}")
        )
        return route.endpoint

    def test_approval_creates_one_linked_contact_without_email_consent(self):
        from sales_agent import ProspectReview

        connection = ProspectApprovalFakeConnection()
        endpoint = self.make_endpoint(connection)

        first = endpoint(5, ProspectReview(status="approved"), admin={"id": 1})
        self.assertEqual(first["lead_id"], 77)
        self.assertEqual(connection.prospect["lead_id"], 77)
        self.assertEqual(len(connection.lead_insert_params), 1)
        sql, params = connection.lead_insert_params[0]
        self.assertIn("VALUES (?,NULL,?,?,?,?,?,?,?,?, 'new',?,?)", sql)
        self.assertEqual(params[0], "Estúdio Exemplo")
        self.assertEqual(params[8], "unknown")
        self.assertEqual(params[3], "angola")
        self.assertEqual(params[4], "studio")
        self.assertTrue(connection.committed)
        self.assertEqual(connection.events[0][0], 77)
        self.assertEqual(connection.events[0][1], "prospect_approved")

        second = endpoint(5, ProspectReview(status="approved"), admin={"id": 1})
        self.assertEqual(second["lead_id"], 77)
        self.assertEqual(len(connection.lead_insert_params), 1)
        self.assertEqual(connection.prospect["lead_id"], 77)



class EmailConsentEvidenceTests(unittest.TestCase):
    def test_admin_cannot_grant_email_consent_manually(self):
        source = (BACKEND / "sales_agent.py").read_text(encoding="utf-8")
        create = source.split('    @router.post("/leads")', 1)[1].split('    @router.patch("/leads/{lead_id}")', 1)[0]
        update = source.split('    @router.patch("/leads/{lead_id}")', 1)[1].split('    @router.post("/leads/{lead_id}/enrich")', 1)[0]
        self.assertIn('data.consent_status == "opted_in"', create)
        self.assertIn('changes.get("consent_status") == "opted_in"', update)
        self.assertIn("403", update)

    def test_campaign_eligibility_requires_confirmed_evidence_and_email(self):
        source = (BACKEND / "sales_agent.py").read_text(encoding="utf-8")
        send = source.split('    @router.post("/campaigns/{campaign_id}/send")', 1)[1].split('    @router.get("/deliveries")', 1)[0]
        self.assertGreaterEqual(send.count("sales_email_consents"), 2)
        self.assertIn("c.status='confirmed'", send)
        self.assertIn("email IS NOT NULL", send)
        self.assertIn("BTRIM(email)<>''", send)

    def test_public_confirmation_records_explicit_consent(self):
        source = (BACKEND / "sales_agent.py").read_text(encoding="utf-8")
        public_get = source.split('    @router.get("/consent/{token}")', 1)[1].split('    @router.post("/consent/{token}")', 1)[0]
        public_post = source.split('    @router.post("/consent/{token}")', 1)[1].split('    @router.get("/campaigns")', 1)[0]
        self.assertNotIn("Depends(admin_user)", public_get)
        self.assertNotIn("Depends(admin_user)", public_post)
        self.assertIn("data.accepted", public_post)
        self.assertIn("confirmed_at", public_post)
        self.assertIn("consent_text", public_post)
        self.assertIn("confirmation_source='public_form'", public_post)
        self.assertIn("consent_status='opted_in'", public_post)

    def test_legacy_opted_in_without_evidence_is_demoted(self):
        source = (BACKEND / "sales_agent.py").read_text(encoding="utf-8")
        self.assertIn("SET consent_status='unknown'", source)
        self.assertIn("NOT EXISTS (", source)
        self.assertIn("c.status='confirmed'", source)

if __name__ == "__main__":
    unittest.main()


class SmartProspectingModelTests(unittest.TestCase):
    def test_prospect_search_defaults_to_all_four_segments(self):
        from sales_agent import ProspectSearchRequest
        request = ProspectSearchRequest()
        self.assertEqual(set(request.segments), {
            "studio", "agency", "artist_professional", "artist_amateur"
        })
        self.assertEqual(request.market, "angola")
        self.assertEqual(request.limit, 10)

    def test_prospect_search_rejects_unknown_segment(self):
        from sales_agent import ProspectSearchRequest
        with self.assertRaises(ValidationError):
            ProspectSearchRequest(segments=["scraped_email_list"])

    def test_prospect_review_only_allows_approve_or_reject(self):
        from sales_agent import ProspectReview
        self.assertEqual(ProspectReview(status="approved").status, "approved")
        with self.assertRaises(ValidationError):
            ProspectReview(status="send_email")


class SalesAgentRegressionSourceTests(unittest.TestCase):
    def test_lead_search_escapes_like_wildcards_for_psycopg(self):
        source = (BACKEND / "sales_agent.py").read_text(encoding="utf-8")
        self.assertIn("LIKE '%%' || LOWER(?) || '%%'", source)

    def test_prospecting_uses_openrouter_free_with_optional_gemini_fallback(self):
        source = (BACKEND / "sales_agent.py").read_text(encoding="utf-8")
        self.assertIn('os.getenv("OPENROUTER_API_KEY"', source)
        self.assertIn('os.getenv("OPENROUTER_MODEL", "openrouter/free")', source)
        self.assertIn("openrouter.ai/api/v1/chat/completions", source)
        self.assertIn("models/gemini-3.5-flash-lite:generateContent", source)
        self.assertIn('providers.append(("gemini", gemini_key))', source)
        self.assertIn("_call_prospecting_ai(prompt)", source)
        self.assertIn("_search_public_web(query", source)
        self.assertIn("verified_source_urls =", source)
        self.assertIn("verified_source_hosts =", source)
        self.assertNotIn('"tools": [{"google_search": {}}]', source)
        self.assertIn("parse_qs(parsed.query)", source)

    def test_openrouter_uses_json_mode_and_extracts_chat_completion_content(self):
        source = (BACKEND / "sales_agent.py").read_text(encoding="utf-8")
        self.assertIn('"response_format": {"type": "json_object"}', source)
        self.assertIn('message.get("content")', source)
        self.assertIn('"Authorization": "Bearer " + api_key', source)

    def test_prospecting_queries_do_not_filter_for_our_own_brand(self):
        source = (BACKEND / "sales_agent.py").read_text(encoding="utf-8")
        self.assertIn('"estúdio de gravação"', source)
        self.assertIn('"agência de publicidade"', source)
        self.assertIn('"músico profissional"', source)
        self.assertIn('"artista independente"', source)
        self.assertIn('queries.append(f"{term} {place} música contacto")', source)
        self.assertIn('queries.append(f"{term} {place} music artist business")', source)
        self.assertIn('Analisa TODOS os títulos e excertos', source)
        self.assertNotIn('StudioMusic AI"', source)


class PublicSearchFallbackTests(unittest.TestCase):
    def test_duckduckgo_parser_accepts_html_and_lite_result_classes(self):
        from sales_agent import _DuckDuckGoResultsParser
        parser = _DuckDuckGoResultsParser()
        parser.feed(
            '<a class="result-link" href="https://example.org/lite">Lite title</a>'
            '<td class="result-snippet">Lite snippet</td>'
            '<a class="result__a" href="https://example.org/html">HTML title</a>'
            '<div class="result__snippet">HTML snippet</div>'
        )
        self.assertEqual(len(parser.results), 2)
        self.assertEqual(parser.results[0]["title"], "Lite title")
        self.assertEqual(parser.results[1]["title"], "HTML title")

    def test_public_search_has_independent_bing_fallback_and_safe_diagnostics(self):
        source = (BACKEND / "sales_agent.py").read_text(encoding="utf-8")
        self.assertIn("lite.duckduckgo.com/lite/", source)
        self.assertIn("www.bing.com/search?format=rss", source)
        self.assertIn("Nenhum fornecedor de pesquisa pública devolveu fontes", source)
        self.assertIn("Os fornecedores de pesquisa pública não devolveram fontes", source)

    def test_prospecting_audit_uses_single_item_parameter_tuple(self):
        source = (BACKEND / "sales_agent.py").read_text(encoding="utf-8")
        self.assertIn('"Pesquisa IA: " + str(len(saved)) + " novas oportunidades; mercado " + data.market + ".",))', source)

    def test_gemini_503_is_retried_and_reported_as_temporary_unavailability(self):
        source = (BACKEND / "sales_agent.py").read_text(encoding="utf-8")
        self.assertIn("for attempt in range(3):", source)
        self.assertIn("retry_exc.code not in (429, 502, 503, 504)", source)
        self.assertIn("time.sleep(attempt + 1)", source)
        self.assertIn("Os provedores de IA estão temporariamente indisponíveis", source)



class ProspectNormalisationTests(unittest.TestCase):
    def test_model_segment_labels_are_normalised_to_api_keys(self):
        from sales_agent import _normalise_prospect_segment
        cases = {
            "estúdios de gravação": "studio",
            "agências de publicidade": "agency",
            "músicos profissionais": "artist_professional",
            "artistas amadores": "artist_amateur",
            "artist_professional": "artist_professional",
        }
        for supplied, expected in cases.items():
            with self.subTest(supplied=supplied):
                self.assertEqual(_normalise_prospect_segment(supplied), expected)

    def test_unknown_model_segment_is_not_accepted(self):
        from sales_agent import _normalise_prospect_segment
        self.assertEqual(_normalise_prospect_segment("influencer"), "")


class ProspectApprovalConversionRegressionTests(unittest.TestCase):
    def test_startup_backfills_previously_approved_prospects_without_duplicate_email_or_consent(self):
        source = (BACKEND / "sales_agent.py").read_text(encoding="utf-8")
        self.assertIn("def _sync_approved_prospects(connection):", source)
        self.assertIn("WHERE status='approved' AND lead_id IS NULL", source)
        self.assertIn("FOR UPDATE", source)
        self.assertIn("VALUES (?,NULL,?,?,?,?,?,?,?,?, 'new',NOW(),NOW())", source)
        self.assertIn('"ai_prospecting"', source)
        self.assertIn('"unknown"', source)
        self.assertIn("_sync_approved_prospects(connection)", source)

    def test_lead_list_repairs_approved_prospects_before_selecting_contacts(self):
        source = (BACKEND / "sales_agent.py").read_text(encoding="utf-8")
        lead_list = source.split('    @router.get("/leads")', 1)[1].split('    @router.post("/leads")', 1)[0]
        self.assertIn("_sync_approved_prospects(connection)", lead_list)
        self.assertIn("if recovered:", lead_list)
        self.assertIn("connection.commit()", lead_list)

    def test_approval_creates_linked_lead_without_email_or_consent(self):
        source = (BACKEND / "sales_agent.py").read_text(encoding="utf-8")
        self.assertIn("ADD COLUMN IF NOT EXISTS lead_id BIGINT REFERENCES sales_leads(id)", source)
        self.assertIn("ALTER TABLE sales_leads ALTER COLUMN email DROP NOT NULL", source)
        self.assertIn("INSERT INTO sales_leads", source)
        self.assertIn("VALUES (?,NULL,?,?,?,?,?,?,?,?, 'new',?,?)", source)
        self.assertIn('"ai_prospecting"', source)
        self.assertIn('"unknown"', source)
        self.assertIn('UPDATE sales_prospects SET lead_id=? WHERE id=?', source)

    def test_approval_is_idempotent_and_does_not_grant_email_consent(self):
        source = (BACKEND / "sales_agent.py").read_text(encoding="utf-8")
        self.assertIn('if data.status == "approved" and not lead_id:', source)
        self.assertIn('lead_id = row["lead_id"]', source)
        self.assertIn("consent_status", source)
        self.assertIn('"unknown"', source)

    def test_provider_is_returned_for_ui_diagnostics(self):
        source = (BACKEND / "sales_agent.py").read_text(encoding="utf-8")
        self.assertIn('"ai_provider": ai_provider', source)


class SalesContactEnrichmentTests(unittest.TestCase):
    def test_rejects_placeholder_and_technical_emails(self):
        self.assertEqual(_clean_email("info@meusite.com"), "")
        self.assertEqual(_clean_email("f36cc48fb72b4d298c835f2793cf3b84@sentry-next.wixpress.com"), "")
        self.assertEqual(_clean_email("contacto@bemdoce.ao"), "contacto@bemdoce.ao")

    def test_rejects_short_or_invalid_phone_fragments(self):
        self.assertEqual(_clean_phone("06 04"), "")
        self.assertEqual(_clean_phone("111111111"), "")
        self.assertEqual(_clean_phone("+244 924 556 077"), "+244924556077")

    def test_contact_page_must_not_be_a_static_asset(self):
        self.assertFalse(_valid_contact_page("https://example.ao/wp-content/styles.css?ver=1"))
        self.assertTrue(_valid_contact_page("https://example.ao/contactos/"))


class SalesAgentCleanupFeatureTests(unittest.TestCase):
    def test_approved_contact_cleanup_is_admin_only_and_preserves_audit_dependencies(self):
        source = (BACKEND / "sales_agent.py").read_text(encoding="utf-8")
        route = source.split('    @router.delete("/prospecting/approved")', 1)[1].split('    @router.get("/events")', 1)[0]
        self.assertIn("Depends(admin_user)", route)
        self.assertIn("WHERE status='approved'", route)
        self.assertIn('lead["source"] != "ai_prospecting"', route)
        self.assertIn("sales_email_consents", route)
        self.assertIn("sales_campaign_deliveries", route)
        self.assertIn("DELETE FROM sales_leads", route)
        self.assertIn("DELETE FROM sales_prospects", route)
        self.assertIn('"skipped": skipped', route)
        # psycopg2 treats percent signs as placeholders when query parameters are supplied.
        self.assertIn("event_type NOT LIKE '%%consent%%'", route)
        self.assertIn("event_type NOT LIKE 'email_%%'", route)
        self.assertIn("event_type NOT LIKE 'delivery_%%'", route)
        self.assertIn("event_type NOT LIKE 'campaign_send_%%'", route)

    def test_recent_history_cleanup_preserves_consent_email_and_delivery_audit(self):
        source = (BACKEND / "sales_agent.py").read_text(encoding="utf-8")
        route = source.split('    @router.delete("/events")', 1)[1].split("    return router", 1)[0]
        self.assertIn("Depends(admin_user)", route)
        self.assertIn("DELETE FROM sales_agent_events", route)
        self.assertIn("event_type NOT LIKE '%%consent%%'", route)
        self.assertIn("event_type NOT LIKE 'email_%%'", route)
        self.assertIn("event_type NOT LIKE 'delivery_%%'", route)
        self.assertIn("event_type NOT LIKE 'campaign_send_%%'", route)

    def test_cleanup_actions_are_visible_and_require_confirmation(self):
        html = (BACKEND.parent / "frontend" / "sales-agent.html").read_text(encoding="utf-8")
        js = (BACKEND.parent / "frontend" / "sales-agent.js").read_text(encoding="utf-8")
        self.assertIn('id="deleteApprovedProspectsBtn"', html)
        self.assertIn('id="clearEventsBtn"', html)
        self.assertIn('if(!confirm("Apagar TODAS as oportunidades aprovadas', js)
        self.assertIn('if(!confirm("Limpar o histórico operacional recente?', js)


class ApprovedProspectSelectionTests(unittest.TestCase):
    def test_delete_request_accepts_selected_ids_and_empty_means_all(self):
        from sales_agent import ApprovedProspectDelete
        self.assertEqual(ApprovedProspectDelete(ids=[2, 4]).ids, [2, 4])
        self.assertEqual(ApprovedProspectDelete().ids, [])

    def test_cleanup_route_filters_selected_ids_and_rechecks_approved_status(self):
        source = (BACKEND / "sales_agent.py").read_text(encoding="utf-8")
        route = source.split('    @router.delete("/prospecting/approved")', 1)[1].split('    @router.get("/events")', 1)[0]
        self.assertIn("data: ApprovedProspectDelete = None", route)
        self.assertIn("id IN ({placeholders})", route)
        self.assertIn("status='approved' AND id IN", route)
        self.assertIn("DELETE FROM sales_prospects WHERE id=? AND status='approved'", route)

    def test_approved_prospects_ui_has_individual_and_select_all_actions(self):
        html = (BACKEND.parent / "frontend" / "sales-agent.html").read_text(encoding="utf-8")
        js = (BACKEND.parent / "frontend" / "sales-agent.js").read_text(encoding="utf-8")
        self.assertIn('id="selectAllApprovedProspects"', html)
        self.assertIn('id="deleteSelectedApprovedProspects"', html)
        self.assertIn('data-delete-approved=', js)
        self.assertIn('data-approved-select=', js)
        self.assertIn('data-approved-select', js)
