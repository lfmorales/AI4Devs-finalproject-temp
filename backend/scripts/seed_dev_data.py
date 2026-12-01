"""Seed development database with minimal data.

This script idempotently loads:
- Roles: operations, business, finance, trading
- Master data: holding groups, agencies, advertisers, DSPs, channels, formats, campaign types, sectors, sales reps
- Developer user: email from SEED_USER_EMAIL env var, assigned the operations and finance roles
- Channels: the closed catalogue Directo, Deal, DOOH and CTV
- Margin example data (fictitious): one any-channel rebate schedule for the default group, one for CTV only,
  and one platform rate

Run: DATABASE_URL=... SEED_USER_EMAIL=dev@example.com python -m scripts.seed_dev_data
"""

import os
import sys
from datetime import date
from decimal import Decimal

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker


DEVELOPER_ROLES = ("operations", "finance")


def seed(session: Session, seed_email: str) -> None:
    """Load the development data idempotently. The caller owns the session; this commits it on success."""
    print(f"Seeding database with user email: {seed_email}")

    # 1. Seed roles (if not exist)
    session.execute(text("""
        INSERT INTO roles (name) VALUES
        ('operations'), ('business'), ('finance'), ('trading')
        ON CONFLICT (name) DO NOTHING
    """))
    print("✓ Roles seeded")

    # 2. Seed holding groups (if not exist)
    session.execute(text("""
        INSERT INTO holding_groups (name) VALUES
        ('Default Holding Group')
        ON CONFLICT (name) DO NOTHING
    """))
    print("✓ Holding groups seeded")

    # 3. Seed agencies (if not exist)
    session.execute(text("""
        INSERT INTO agencies (holding_group_id, name) VALUES
        (
            (SELECT id FROM holding_groups WHERE name = 'Default Holding Group'),
            'Test Agency'
        )
        ON CONFLICT (name) DO NOTHING
    """))
    print("✓ Agencies seeded")

    # 4. Seed advertisers (if not exist)
    session.execute(text("""
        INSERT INTO advertisers (name) VALUES
        ('Test Advertiser')
        ON CONFLICT (name) DO NOTHING
    """))
    print("✓ Advertisers seeded")

    # 5. Seed DSPs (if not exist)
    session.execute(text("""
        INSERT INTO dsps (name, is_active) VALUES
        ('Adform', true),
        ('Equativ', true),
        ('Displayce', false)
        ON CONFLICT (name) DO NOTHING
    """))
    print("✓ DSPs seeded")

    # 6. Seed channels (if not exist): the closed catalogue. Each channel keeps its own rebate counter; DOOH counts its volume in OTS, the others in impressions.
    session.execute(text("""
        INSERT INTO channels (name, delivery_metric) VALUES
        ('Directo', 'impressions'), ('Deal', 'impressions'), ('DOOH', 'ots'), ('CTV', 'impressions')
        ON CONFLICT (name) DO NOTHING
    """))
    print("✓ Channels seeded")

    # 7. Seed formats (if not exist)
    session.execute(text("""
        INSERT INTO formats (name, kind) VALUES
        ('Banner', 'display'), ('Native', 'display'), ('Video', 'video')
        ON CONFLICT (name) DO NOTHING
    """))
    print("✓ Formats seeded")

    # 8. Seed campaign types (if not exist)
    session.execute(text("""
        INSERT INTO campaign_types (name) VALUES
        ('Brand'), ('Performance'), ('Awareness')
        ON CONFLICT (name) DO NOTHING
    """))
    print("✓ Campaign types seeded")

    # 9. Seed sectors (if not exist)
    session.execute(text("""
        INSERT INTO sectors (name) VALUES
        ('Tech'), ('Finance'), ('Retail')
        ON CONFLICT (name) DO NOTHING
    """))
    print("✓ Sectors seeded")

    # 10. Seed sales reps (if not exist)
    session.execute(text("""
        INSERT INTO sales_reps (name) VALUES
        ('Default Sales Rep')
        ON CONFLICT (name) DO NOTHING
    """))
    print("✓ Sales reps seeded")

    # 11. Seed developer user (if not exist) and assign operations role
    session.execute(text("""
        INSERT INTO users (email, full_name, is_active) VALUES
        (:email, :full_name, true)
        ON CONFLICT (email) DO NOTHING
    """), {"email": seed_email, "full_name": "Developer User"})
    print(f"✓ User seeded: {seed_email}")

    # 12. Assign the developer user the roles of the development setup: operations and finance, and nothing removed
    for role_name in DEVELOPER_ROLES:
        session.execute(text("""
            INSERT INTO user_roles (user_id, role_id)
            SELECT u.id, r.id FROM users u, roles r
            WHERE u.email = :email AND r.name = :role
            ON CONFLICT (user_id, role_id) DO NOTHING
        """), {"email": seed_email, "role": role_name})
        print(f"✓ Assigned {role_name} role to {seed_email}")

    # 13. Margin example data. FICTITIOUS: one any-channel rebate schedule and one platform rate so the margin
    # screens have something to calculate with in development. They are not the negotiated figures.
    session.execute(text("""
        INSERT INTO rebate_schedules (holding_group_id, valid_from)
        SELECT g.id, DATE '2026-01-01' FROM holding_groups g
        WHERE g.name = 'Default Holding Group'
          AND NOT EXISTS (
              SELECT 1 FROM rebate_schedules s
              WHERE s.holding_group_id = g.id
                AND s.agency_id IS NULL AND s.channel_id IS NULL AND s.scope IS NULL
          )
    """))
    session.execute(text("""
        INSERT INTO rebate_brackets (rebate_schedule_id, position, lower, upper, rate)
        SELECT s.id, b.position, b.lower, b.upper, b.rate
        FROM rebate_schedules s
        JOIN holding_groups g ON g.id = s.holding_group_id AND g.name = 'Default Holding Group'
        CROSS JOIN (VALUES (1, 0::numeric, 100000::numeric, 0.10::numeric), (2, 100000::numeric, NULL::numeric, 0.15::numeric))
            AS b(position, lower, upper, rate)
        WHERE s.agency_id IS NULL AND s.channel_id IS NULL AND s.scope IS NULL
          AND NOT EXISTS (SELECT 1 FROM rebate_brackets x WHERE x.rebate_schedule_id = s.id)
    """))
    print("✓ Example rebate schedule seeded (fictitious)")

    # 13b. A second FICTITIOUS schedule of the same group for CTV only, so a CTV line resolves a channel-specific
    # schedule (group and channel) while every other channel keeps the any-channel one.
    session.execute(text("""
        INSERT INTO rebate_schedules (holding_group_id, channel_id, valid_from)
        SELECT g.id, c.id, DATE '2026-01-01'
        FROM holding_groups g JOIN channels c ON c.name = 'CTV'
        WHERE g.name = 'Default Holding Group'
          AND NOT EXISTS (
              SELECT 1 FROM rebate_schedules s
              WHERE s.holding_group_id = g.id
                AND s.agency_id IS NULL AND s.channel_id = c.id AND s.scope IS NULL
          )
    """))
    session.execute(text("""
        INSERT INTO rebate_brackets (rebate_schedule_id, position, lower, upper, rate)
        SELECT s.id, b.position, b.lower, b.upper, b.rate
        FROM rebate_schedules s
        JOIN holding_groups g ON g.id = s.holding_group_id AND g.name = 'Default Holding Group'
        JOIN channels c ON c.id = s.channel_id AND c.name = 'CTV'
        CROSS JOIN (VALUES (1, 0::numeric, 50000::numeric, 0.05::numeric), (2, 50000::numeric, NULL::numeric, 0.08::numeric))
            AS b(position, lower, upper, rate)
        WHERE s.agency_id IS NULL AND s.scope IS NULL
          AND NOT EXISTS (SELECT 1 FROM rebate_brackets x WHERE x.rebate_schedule_id = s.id)
    """))
    print("✓ Example CTV rebate schedule seeded (fictitious)")
    session.execute(text("""
        INSERT INTO platform_rate_settings (level, agency_id, rate_per_thousand, created_by)
        SELECT 'agency', a.id, 1.10, u.id FROM agencies a, users u
        WHERE a.name = 'Test Agency' AND u.email = :email
          AND NOT EXISTS (SELECT 1 FROM platform_rate_settings p WHERE p.level = 'agency' AND p.agency_id = a.id)
    """), {"email": seed_email})
    print("✓ Example platform rate seeded (fictitious)")

    session.commit()
    print("\n✓ Database seeded successfully")


def main():
    db_url = os.environ.get("DATABASE_URL")
    if not db_url:
        print("ERROR: DATABASE_URL environment variable not set")
        sys.exit(1)

    seed_email = os.environ.get("SEED_USER_EMAIL")
    if not seed_email:
        print("ERROR: SEED_USER_EMAIL environment variable not set")
        sys.exit(1)

    engine = create_engine(db_url)
    SessionLocal = sessionmaker(bind=engine)
    session = SessionLocal()

    try:
        seed(session, seed_email)
    except Exception as e:
        session.rollback()
        print(f"ERROR: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)

    finally:
        session.close()


if __name__ == "__main__":
    main()
