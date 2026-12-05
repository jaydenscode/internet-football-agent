"""Internet Football posting agent.

  python run.py tick              # scheduler: posts only if a planned slot is due (run every 20-30 min)
  python run.py now               # make one post right now
  python run.py now --evergreen   # force a debate/lineup/nostalgia post
  python run.py now --trending    # force a post about today's hottest story
  python run.py plan              # show today's posting plan
  python run.py trends            # show what's trending right now
  python run.py setup-facebook    # turn FB_USER_TOKEN in .env into a permanent Page token
  python run.py check             # verify the Facebook token
  python run.py samples           # render sample graphics for every template
  python run.py photos            # test the photo search (nothing is posted)
"""
import argparse
import sys
import warnings

warnings.filterwarnings("ignore", message=".*OpenSSL.*")

from agent import config, facebook, graphics, photos, scheduler, sources  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["tick", "now", "plan", "trends", "check", "samples", "setup-facebook", "photos"])
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--evergreen", action="store_true")
    g.add_argument("--trending", action="store_true")
    args = ap.parse_args()

    print(f"[mode] {'DRY RUN (nothing is posted to Facebook)' if config.DRY_RUN else 'LIVE (posting to Facebook)'}")

    if args.command == "tick":
        scheduler.tick()
    elif args.command == "now":
        force = "evergreen" if args.evergreen else "trending" if args.trending else None
        scheduler.make_one_post(slot_note="Manual post requested.", force=force)
    elif args.command == "plan":
        from datetime import datetime
        plan = scheduler.todays_plan(datetime.now(config.tz()))
        print(f"{plan['date']}: {plan['target']} posts planned ({config.TIMEZONE})")
        for s in plan["slots"]:
            print(f"  {s['time'][11:16]}  {s['status']:<13} {s['note']}")
    elif args.command == "trends":
        for s in sources.trending_stories():
            print(f"{s['buzz_score']:>5}  ({s['outlet_count']} outlets, {s['freshest_hours_ago']}h)  {s['headline']}")
    elif args.command == "check":
        info = facebook.verify()
        print(f"Token OK for page: {info.get('name')} (id {info.get('id')}, followers {info.get('followers_count')})")
    elif args.command == "setup-facebook":
        info = facebook.setup_from_user_token()
        print(f"Saved a permanent Page token for: {info['name']} (id {info['id']}). "
              f"Can post: {'yes' if info['can_post'] else 'NO - check your Page role'}")
    elif args.command == "samples":
        graphics.render_samples()
    elif args.command == "photos":
        queries = ["Bill Belichick North Carolina Tar Heels sideline", "Ohio State Buckeyes football game",
                   "Tim Tebow Florida Gators", "Jalen Hurts Eagles"]
        found = sum(1 for q in queries if photos.find_photo(q))
        print(f"[photos] found a photo for {found} of {len(queries)} searches")
    return 0


if __name__ == "__main__":
    sys.exit(main())
