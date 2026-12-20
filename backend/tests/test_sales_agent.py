"""Regression tests for the StudioMusic Sales Agent validation and delivery guards."""
import ast
import pathlib
import sys
import unittest

BACKEND = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from sales_agent import LeadCreate, CampaignCreate  # noqa: E402
from pydantic import ValidationError  # noqa: E402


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
    def test_send_endpoint_requires_smtp_and_approved_campaign(self):
        source = (BACKEND / "sales_agent.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        send_function = None
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == "send_campaign":
                send_function = node
                break
        self.assertIsNotNone(send_function)
        body = ast.get_source_segment(source, send_function)
        self.assertIn('if not host or not sender:', body)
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

    def test_manual_delivery_review_requires_reason_and_uncertain_state(self):
        source = (BACKEND / "sales_agent.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        review = next(
            node for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef) and node.name == "review_delivery"
        )
        body = ast.get_source_segment(source, review)
        self.assertIn('Depends(admin_user)', body)
        self.assertIn('delivery["status"] != "unknown"', body)
        self.assertIn("status='unknown'", body)
        self.assertIn("data.reason.strip()", body)
        self.assertIn("delivery_manually_reviewed", body)
        self.assertIn("UPDATE sales_campaign_deliveries", body)

    def test_delivery_schema_has_unique_campaign_lead_and_uncertain_state(self):
        source = (BACKEND / "sales_agent.py").read_text(encoding="utf-8")
        self.assertIn("UNIQUE (campaign_id, lead_id)", source)
        self.assertIn("'pending','sending','sent','failed','unknown','skipped'", source)

    def test_send_query_excludes_unknown_opt_out_and_do_not_contact(self):
        source = (BACKEND / "sales_agent.py").read_text(encoding="utf-8")
        self.assertIn('"consent_status=\'opted_in\'"', source)
        self.assertIn('"do_not_contact=FALSE"', source)
        self.assertIn('"status<>\'disqualified\'"', source)


if __name__ == "__main__":
    unittest.main()
