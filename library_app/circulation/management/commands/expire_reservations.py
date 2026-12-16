from django.core.management.base import BaseCommand

from circulation.reservations import refresh_reservations


class Command(BaseCommand):
    help = "Expire waiting and pickup reservations, then offer released copies to the queue."

    def handle(self, *args, **options):
        count = refresh_reservations()
        self.stdout.write(self.style.SUCCESS(f"已处理 {count} 条过期预约，并按队列分配可用副本。"))
