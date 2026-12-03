import time
import random
from engine.logger import info, warn, error

# =========================
# ENGINE LOGIC
# =========================
from engine.logic.customer_loader import load_all_customers
from engine.logic.post_loader import load_posts
from engine.logic.demo_guard import demo_allowed, mark_demo_post_done
from engine.logic.checkpoint_manager import (
    load as load_checkpoint,
    save as save_checkpoint,
    clear as clear_checkpoint,
)
from engine.logic.action_registry import build as build_actions
from engine.logic.comment_loader import load_random_comment
from engine.logic.delivery_tracker import mark_post_delivered

from engine.logic.rate_limiter import can_perform, record_action
from engine.logic.action_probability import (
    should_perform,
    DEMO_PROBABILITY,
    PAID_PROBABILITY,
)
from engine.logic.execution_window import enforce_execution_window
from engine.logic.device_caps import device_can_perform, record_device_action
from engine.logic.device_status import get_expected_accounts
from engine.logic.remote_config import get_config, kill_switch_active

# 🔥 Phase-3 Rotation
from engine.logic.customer_cycle import (get_next_customer,mark_customer_completed,)

# =========================
# UI
# =========================
from engine.ui.splash import show as show_splash
from engine.ui.instagram import (
    open_instagram,
    ui_open_profile_by_username,
    open_post_by_url,
)
from engine.ui.story_view_like import story_view_like
from engine.ui.actions import should_skip_actions
from engine.ui.view import view_post
from engine.ui.like import like_post as ui_like_post
from engine.ui.comment import post_comment
from engine.ui.gif import post_gif_comment
from engine.ui.repost import repost_post as ui_repost_post
from engine.ui.share import share_post as ui_share_post
from engine.ui.save import save_post as ui_save_post
from engine.ui.interested import mark_post_interested
from engine.ui.switch_account import switch_account
from engine.ui.add_to_story import add_to_story

# =========================
# CONFIG
# =========================
ACCOUNT_COOLDOWN = 3
CYCLE_COOLDOWN = 5


# =========================
# ACTION EXECUTORS
# =========================
def open_profile_by_username(device_id, account, customer):
    info(f"[{account}] Open profile @{customer['username']}", device_id)
    return ui_open_profile_by_username(device_id, customer["username"])


def like_post(device_id, account):
    return ui_like_post(device_id)


def comment_post(device_id,account,customer,post):
    comment = load_random_comment(
        customer_id=customer["customer_id"],
        shortcode=post.get("shortcode")
    )
    if not comment:
        return False
    return post_comment(device_id,comment)


def gif_comment(device_id, account):
    return post_gif_comment(device_id)


def save_post(device_id, account):
    return ui_save_post(device_id)


def share_post(device_id, account):
    return ui_share_post(device_id)


def repost_post(device_id, account):
    return ui_repost_post(device_id)


def interested_post(device_id, account):
    return mark_post_interested(device_id)


def add_to_story_post(device_id, account):
    return add_to_story(device_id)


ACTION_EXECUTORS = {
    "like": like_post,
    "comment": comment_post,
    "gif_comment": gif_comment,
    "save": save_post,
    "share": share_post,
    "repost": repost_post,
    "interested": interested_post,
    "add_to_story": add_to_story_post,
}


# =========================
# MAIN DEVICE WORKER
# =========================
def device_worker(device_id):

    info("Worker started", device_id)

    # -------------------------
    # Kill switch
    # -------------------------
    enabled, message = kill_switch_active()

    if enabled:
        error(f"KILL SWITCH ACTIVE: {message}", device_id)
        return

    # -------------------------
    # Splash
    # -------------------------
    show_splash(1)

    # -------------------------
    # Checkpoint
    # -------------------------
    state = load_checkpoint(device_id) or {}

    account_index = state.get("account_index", 0)
    active_account = state.get("active_account")

    # -------------------------
    # Customers
    # -------------------------
    customers = load_all_customers()

    demo_customers = []
    paid_customers = []

    for c in customers:

        if c.get("type") == "demo":

            if demo_allowed(c, device_id):
                demo_customers.append(c)

        else:
            paid_customers.append(c)

    eligible = demo_customers + paid_customers

    if not eligible:
        warn("No eligible customers", device_id)
        return

    eligible_ids = [
        c["customer_id"]
        for c in eligible
    ]

    # =========================
    # CUSTOMER SELECTION LOOP
    # =========================
    customer = None
    post = None

    #while True: #Post Cycle Issue - Temporary Fix September 2026
    for _ in range(30):
        #open_instagram(device_id)

        # -------------------------
        # Resume checkpoint
        # -------------------------
        if state.get("customer_id"):

            customer = next(
                (
                    c for c in eligible
                    if c["customer_id"] == state["customer_id"]
                ),
                None,
            )

            if customer:

                info(
                    f"Resuming customer "
                    f"{customer['customer_id']}",
                    device_id
                )

                plan_type = customer.get(
                    "plan",
                    {}
                ).get(
                    "type",
                    "multi_post_per_day"
                )

                # ---------------------------------
                # SINGLE POST PLAN
                # Resume same post
                # ---------------------------------

                if plan_type == "single_post_per_day":

                    post = state.get("post")

                # ---------------------------------
                # MULTI POST PLAN
                # Always rotate fresh post
                # ---------------------------------

                else:

                    posts = load_posts(
                        customer,
                        device_id
                    )

                    if not posts:

                        mark_customer_completed(
                            device_id,
                            customer["customer_id"]
                        )

                        clear_checkpoint(device_id)

                        state = {}
                        customer = None

                        continue

                    post = posts[0]

                    save_checkpoint(device_id, {
                        "customer_id": customer["customer_id"],
                        "post": post,
                        "account_index": account_index,
                        "active_account": active_account,
                    })

            else:

                clear_checkpoint(device_id)

                state = {}
                customer = None

        # -------------------------
        # Fresh customer selection
        # -------------------------
        if not customer:

            next_customer_id = get_next_customer(
                device_id,
                eligible_ids
            )

            if not next_customer_id:
                warn("No next customer found", device_id)
                return

            customer = next(
                (
                    c for c in eligible
                    if c["customer_id"] == next_customer_id
                ),
                None,
            )

            if not customer:
                warn("Customer missing from pool", device_id)
                return

            posts = load_posts(
                customer,
                device_id
            )

            # -------------------------
            # No eligible posts
            # -------------------------
            if not posts:

                mark_customer_completed(
                    device_id,
                    customer["customer_id"]
                )

                clear_checkpoint(device_id)

                state = {}
                customer = None

                continue

            # -------------------------
            # Valid customer
            # -------------------------
            post = posts[0]

            active_account = None
            account_index = 0

            save_checkpoint(device_id, {
                "customer_id": customer["customer_id"],
                "post": post,
                "account_index": 0,
                "active_account": None,
            })

        break

    # =========================
    # REMOTE CONFIG
    # =========================
    profile = (
        "demo"
        if customer.get("type") == "demo"
        else "paid"
    )

    rate_limits = get_config(
        "limits",
        {}
    ).get(profile, {})

    action_probability = (
        DEMO_PROBABILITY
        if profile == "demo"
        else PAID_PROBABILITY
    )

    execution_window = get_config(
        "execution_window",
        {}
    ).get(profile, {})

    device_caps = get_config(
        "device_caps",
        {}
    ).get(profile, {})

    enforce_execution_window(
        execution_window,
        device_id
    )

    # =========================
    # ACCOUNT SWITCH LIMIT
    # =========================
    max_account_switches = random.randint(20, 30)

    account_switch_count = 0

    info(
        f"Account Switch Cap for This Cycle: "
        f"{max_account_switches}",
        device_id
    )

    # =========================
    # ACCOUNT LOOP
    # =========================
    open_instagram(device_id)
    while True:
        if account_switch_count >= max_account_switches:

            info(
                f"Account switch limit reached "
                f"({account_switch_count}/"
                f"{max_account_switches})",
                device_id
            )

            break

        # -------------------------
        # Switch account
        # -------------------------
        if not active_account:

            next_account = switch_account(device_id)

            if not next_account:
                break

            active_account = next_account

            account_switch_count += 1

            save_checkpoint(device_id, {
                "customer_id": customer["customer_id"],
                "post": post,
                "account_index": account_index,
                "active_account": active_account,
            })

        info(
            f"Using Account: {active_account}",
            device_id
        )

        # -------------------------
        # Navigation
        # -------------------------
        open_profile_by_username(device_id,active_account,customer)
        story_view_like(device_id)
        open_post_by_url(device_id,post,customer["username"])
        
        # Initial Reel Playback Buffer
        REEL_INITIAL_PLAYBACK_DELAY = random.randint(10, 120)
        info(f"Waiting {REEL_INITIAL_PLAYBACK_DELAY}s for initial Reel playback",device_id)
        time.sleep(REEL_INITIAL_PLAYBACK_DELAY)

        # -------------------------
        # Like gate
        # -------------------------
        action_performed = False
        already_liked = should_skip_actions(device_id)

        # -------------------------
        # Already liked
        # -------------------------
        if already_liked:
            view_post(device_id,1,random.randint(5, 10))

        # -------------------------
        # Execute actions
        # -------------------------
        else:

            actions = build_actions(customer)

            if customer["settings"].get(
                "randomize_action_sequence"
            ):
                random.shuffle(actions)

            for action in actions:

                if not device_can_perform(
                    device_id,
                    action,
                    device_caps
                ):
                    continue

                if not can_perform(
                    device_id,
                    active_account,
                    action,
                    rate_limits
                ):
                    continue

                if not should_perform(
                    action,
                    action_probability
                ):
                    continue

                success = (
                    comment_post(
                        device_id,
                        active_account,
                        customer,
                        post
                    )
                    if action == "comment"
                    else ACTION_EXECUTORS[action](
                        device_id,
                        active_account
                    )
                )

                if success:

                    action_performed = True

                    record_action(
                        device_id,
                        active_account,
                        action
                    )

                    record_device_action(
                        device_id,
                        action
                    )

        # -------------------------
        # Mark delivery
        # -------------------------
        if already_liked or action_performed:

            expected_accounts = get_expected_accounts(
                device_id
            )

            mark_post_delivered(
                customer["customer_id"],
                post["url"],
                device_id,
                active_account,
                expected_accounts=expected_accounts,
                customer_type=profile,
            )

        # -------------------------
        # Reset account
        # -------------------------
        active_account = None

        account_index += 1

        time.sleep(ACCOUNT_COOLDOWN)

    # =========================
    # DEMO ACCOUNTING
    # =========================
    if profile == "demo":
        mark_demo_post_done(
            customer,
            device_id
        )

    # =========================
    # COMPLETE CUSTOMER
    # =========================
    mark_customer_completed(
        device_id,
        customer["customer_id"]
    )

    clear_checkpoint(device_id)

    info(
        f"Cycle Completed for Customer "
        f"{customer['customer_id']}",
        device_id
    )

    time.sleep(CYCLE_COOLDOWN)