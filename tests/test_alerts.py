"""Specification of alert rules (fictive data, reference day 18/12/2026)."""

from datetime import date
from decimal import Decimal

from app.domain.alerts import (
    AGREEMENT_NOTICE_DAYS,
    OVERRUN_RATIO,
    QUOTE_FOLLOW_UP_DAYS,
    InstallFacts,
    QuoteFacts,
    agreement_alerts,
    install_overrun_alerts,
    missing_actual_alerts,
    quote_follow_up_alerts,
    reduced_vat_alerts,
)
from app.domain.catalog import Agreement

TODAY = date(2026, 12, 18)


def _agreement(supplier, end_date, active=True):
    return Agreement(supplier=supplier, active=active, discount_pct=Decimal("5"), end_date=end_date)


def _quote(number, quote_date=date(2026, 12, 1), status="envoye", vat="10", rge=False,
           amount="1000", reminders=0, client="Mme Test"):
    return QuoteFacts(
        number=number, date=quote_date, client=client,
        amount_ht=None if amount is None else Decimal(amount),
        status=status, reminders=reminders,
        vat_rate=None if vat is None else Decimal(vat), rge_mentioned=rge,
    )


def _install(row, planned, actual, day=date(2026, 12, 1), client="M. Test", work="Fenêtre PVC"):
    return InstallFacts(
        excel_row=row, date=day, client=client, work=work,
        planned_hours=Decimal(planned), actual_hours=None if actual is None else Decimal(actual),
    )


def test_thresholds_are_named_constants():
    assert AGREEMENT_NOTICE_DAYS == 30
    assert QUOTE_FOLLOW_UP_DAYS == 10
    assert OVERRUN_RATIO == Decimal("0.20")


# ---------- Supplier agreements ----------

def test_agreement_alerts_flag_expired_and_soon_expiring_agreements():
    agreements = [
        _agreement("K-Line", date(2026, 12, 31)),                     # 13 days left
        _agreement("Millet", date(2026, 6, 30), active=False),        # expired
        _agreement("Bubendorff", date(2027, 1, 17)),                  # 30 days left: not "less than 30"
        _agreement("Deceuninck", date(2027, 1, 16)),                  # 29 days left
        _agreement("Fermée", date(2027, 6, 30), active=False),        # inactive before its end date
        _agreement("Lointain", date(2027, 6, 30)),                    # nothing to say
    ]

    alerts = agreement_alerts(agreements, TODAY)

    assert [(a.rule, a.ref) for a in alerts] == [
        ("accord_expire", "Millet"),
        ("accord_bientot_expire", "K-Line"),
        ("accord_bientot_expire", "Deceuninck"),
        ("accord_expire", "Fermée"),
    ]
    assert alerts[0].facts == {"end_date": date(2026, 6, 30), "active": False}
    assert alerts[1].facts == {"end_date": date(2026, 12, 31), "days_left": 13}
    assert "13 jours" in alerts[1].message
    assert alerts[3].facts == {"end_date": date(2027, 6, 30), "active": False}


def test_agreement_ending_today_is_still_in_force_but_expires_soon():
    alerts = agreement_alerts([_agreement("K-Line", TODAY)], TODAY)

    assert [(a.rule, a.facts["days_left"]) for a in alerts] == [("accord_bientot_expire", 0)]


def test_agreement_ended_yesterday_is_expired():
    alerts = agreement_alerts([_agreement("K-Line", date(2026, 12, 17))], TODAY)

    assert [a.rule for a in alerts] == ["accord_expire"]


def test_no_agreement_gives_no_alert():
    assert agreement_alerts([], TODAY) == []


# ---------- Quotes to follow up ----------

def test_open_quotes_older_than_ten_days_are_listed_oldest_first():
    quotes = [
        _quote("D1", date(2026, 12, 7), status="envoye", amount="1500", reminders=1, client="Mme Blanc"),  # 11 days
        _quote("D2", date(2026, 12, 8), status="envoye"),                       # 10 days: not "more than 10"
        _quote("D3", date(2026, 10, 1), status="relance", reminders=2),         # 78 days
        _quote("D4", date(2026, 11, 1), status="en_attente", amount=None),      # 47 days, no amount
        _quote("D5", date(2026, 1, 5), status="signe"),
        _quote("D6", date(2026, 1, 5), status="perdu"),
        _quote("D7", date(2026, 1, 5), status="a_refaire"),
        _quote("D8", date(2026, 1, 5), status=None),
    ]

    alerts = quote_follow_up_alerts(quotes, TODAY)

    assert [(a.rule, a.ref) for a in alerts] == [
        ("devis_a_relancer", "D3"), ("devis_a_relancer", "D4"), ("devis_a_relancer", "D1"),
    ]
    assert alerts[2].facts == {
        "client": "Mme Blanc", "date": date(2026, 12, 7), "age_days": 11,
        "status": "envoye", "reminders": 1, "amount_ht": Decimal("1500"),
    }
    assert alerts[1].facts["amount_ht"] is None
    assert "11 jours" in alerts[2].message


def test_quotes_of_the_same_age_are_ordered_by_number():
    quotes = [_quote("D9", date(2026, 11, 1)), _quote("D2", date(2026, 11, 1))]

    assert [a.ref for a in quote_follow_up_alerts(quotes, TODAY)] == ["D2", "D9"]


def test_open_quote_without_date_is_not_an_alert():
    assert quote_follow_up_alerts([_quote("D1", None)], TODAY) == []


def test_no_quote_gives_no_follow_up_alert():
    assert quote_follow_up_alerts([], TODAY) == []


# ---------- Reduced VAT without RGE mention ----------

def test_quotes_at_5_5_percent_without_rge_mention_are_listed_by_number():
    quotes = [
        _quote("D3", vat="5.5", rge=False, status="signe", client="M. Arnaud"),
        _quote("D1", vat="5.5", rge=False, status=None),
        _quote("D2", vat="5.5", rge=True),
        _quote("D4", vat="10", rge=False),
        _quote("D5", vat=None, rge=False),
    ]

    alerts = reduced_vat_alerts(quotes)

    assert [(a.rule, a.ref) for a in alerts] == [
        ("tva_reduite_sans_rge", "D1"), ("tva_reduite_sans_rge", "D3"),
    ]
    assert alerts[1].facts == {"client": "M. Arnaud", "vat_rate": Decimal("5.5"), "status": "signe"}


def test_no_quote_gives_no_vat_alert():
    assert reduced_vat_alerts([]) == []


# ---------- Install overruns ----------

def test_installs_more_than_20_percent_over_plan_are_listed_by_date():
    installs = [
        _install(12, "10", "12.5", day=date(2026, 3, 4), client="Mme Zola"),   # +25 %
        _install(10, "11", "14", day=date(2026, 2, 2)),                        # +27.3 %
        _install(11, "10", "12", day=date(2026, 2, 3)),                        # +20 %: not "more than 20 %"
        _install(13, "10", "8"),                                               # under plan
        _install(14, "10", None),                                              # no actual hours
    ]

    alerts = install_overrun_alerts(installs)

    assert [(a.rule, a.ref) for a in alerts] == [
        ("pose_depassement", "ligne 10"), ("pose_depassement", "ligne 12"),
    ]
    assert alerts[0].facts["overrun_pct"] == Decimal("27.3")
    assert alerts[1].facts == {
        "client": "Mme Zola", "work": "Fenêtre PVC", "date": date(2026, 3, 4),
        "planned_hours": Decimal("10"), "actual_hours": Decimal("12.5"), "overrun_pct": Decimal("25.0"),
    }


def test_no_install_gives_no_overrun_alert():
    assert install_overrun_alerts([]) == []


# ---------- Past installs without actual hours ----------

def test_past_installs_without_actual_hours_are_listed_by_date():
    installs = [
        _install(21, "8", None, day=date(2026, 12, 4), client="SCI Les Tilleuls"),
        _install(20, "6", None, day=date(2026, 11, 2)),
        _install(22, "6", None, day=TODAY),                   # today: may not be finished yet
        _install(23, "6", None, day=date(2026, 12, 21)),      # future
        _install(24, "6", "5", day=date(2026, 11, 3)),        # actual hours entered
    ]

    alerts = missing_actual_alerts(installs, TODAY)

    assert [(a.rule, a.ref) for a in alerts] == [
        ("pose_sans_heures_reelles", "ligne 20"), ("pose_sans_heures_reelles", "ligne 21"),
    ]
    assert alerts[1].facts == {
        "client": "SCI Les Tilleuls", "work": "Fenêtre PVC", "date": date(2026, 12, 4),
        "planned_hours": Decimal("8"),
    }


def test_no_install_gives_no_missing_actual_alert():
    assert missing_actual_alerts([], TODAY) == []


def test_every_alert_has_a_non_empty_message():
    alerts = (
        agreement_alerts([_agreement("K-Line", date(2026, 12, 31))], TODAY)
        + quote_follow_up_alerts([_quote("D1", date(2026, 11, 1))], TODAY)
        + reduced_vat_alerts([_quote("D2", vat="5.5")])
        + install_overrun_alerts([_install(1, "10", "15")])
        + missing_actual_alerts([_install(2, "10", None)], TODAY)
    )

    assert len(alerts) == 5
    assert all(alert.message.strip() for alert in alerts)
