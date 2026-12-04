
from datetime import date, datetime, timedelta
from getpass import getpass

from app.database import SessionLocal
from app.models import (
    User, Campaign, Customer, Prediction,
    Assignment, CallLog, FollowUp
)


def main():
    print("=== CampaignIQ Simulation Data Setup ===")

    leader_password = getpass("Set Team Leader password: ")
    agent_password = getpass("Set Calling Agent password: ")

    if len(leader_password) < 10 or len(agent_password) < 10:
        print("Use passwords with at least 10 characters.")
        return

    db = SessionLocal()

    try:
        # Prevent accidental duplicate simulation accounts/data.
        existing = db.query(User).filter(
            User.username.in_(["demo_leader", "demo_agent"])
        ).first()

        if existing:
            print("Simulation users already exist. No records inserted.")
            return

        # 1. USERS: one leader and one calling agent
        leader = User(
            username="demo_leader",
            full_name="Demo Team Leader",
            role="leader",
            email="demo.leader@example.com",
            is_active=True,
            max_capacity=50
        )
        leader.set_password(leader_password)

        agent = User(
            username="demo_agent",
            full_name="Demo Calling Agent",
            role="agent",
            email="demo.agent@example.com",
            is_active=True,
            max_capacity=50
        )
        agent.set_password(agent_password)

        db.add_all([leader, agent])
        db.flush()

        # 2. CAMPAIGN
        campaign = Campaign(
            name="SIMULATION - Term Deposit Campaign",
            product="Term Deposit",
            description="Fictional data for application testing only.",
            target_calls=1,
            start_date=date.today(),
            end_date=date.today() + timedelta(days=30),
            status="created",
            created_by=leader.id
        )
        db.add(campaign)
        db.flush()

        # 3. CUSTOMER
        customer = Customer(
            name="Simulation Customer",
            phone="+910000000001",
            age=35,
            job="admin.",
            marital="single",
            education="university.degree",
            default="no",
            housing="no",
            loan="no",
            contact="cellular",
            month="dec",
            day_of_week="fri",
            campaign=1,
            pdays=999,
            previous=0,
            poutcome="nonexistent",
            emp_var_rate=1.1,
            cons_price_idx=93.994,
            cons_conf_idx=-36.4,
            euribor3m=4.857,
            nr_employed=5191.0,
            campaign_id=campaign.id
        )
        db.add(customer)
        db.flush()

        # 4. PREDICTION
        # This is a synthetic placeholder, NOT an ML model result.
        prediction = Prediction(
            customer_id=customer.id,
            campaign_id=campaign.id,
            model_used="Simulation-only",
            scenario="Synthetic test",
            subscription_probability=0.42,
            priority="Medium",
            predicted_outcome=0,
            missing_features_count=0
        )
        db.add(prediction)
        db.flush()

        # 5. ASSIGNMENT
        assignment = Assignment(
            campaign_id=campaign.id,
            customer_id=customer.id,
            agent_id=agent.id,
            status="in_progress",
            priority="Medium"
        )
        db.add(assignment)
        db.flush()

        # 6. CALL LOG
        call_log = CallLog(
            assignment_id=assignment.id,
            customer_id=customer.id,
            agent_id=agent.id,
            campaign_id=campaign.id,
            call_outcome="No Answer",
            duration_seconds=0,
            remarks="Fictional simulation call."
        )
        db.add(call_log)
        db.flush()

        # 7. FOLLOW-UP
        followup = FollowUp(
            customer_id=customer.id,
            agent_id=agent.id,
            campaign_id=campaign.id,
            call_log_id=call_log.id,
            scheduled_date=datetime.now() + timedelta(days=2),
            notes="Simulation follow-up. Contact customer again.",
            status="pending"
        )
        db.add(followup)

        # Commit all records together.
        db.commit()

        print("\nSUCCESS: Simulation records inserted.")
        print("Team Leader username: demo_leader")
        print("Calling Agent username: demo_agent")
        print("\nInserted records:")

        for model in [User, Campaign, Customer, Prediction,
                      Assignment, CallLog, FollowUp]:
            print(f"{model.__tablename__}: {db.query(model).count()}")

        print("\nBoth accounts are ready for login.")
        print("Use the passwords you entered above.")

    except Exception as error:
        db.rollback()
        print("\nERROR: Transaction rolled back.")
        print(type(error).__name__, str(error))

    finally:
        db.close()


if __name__ == "__main__":
    main()
