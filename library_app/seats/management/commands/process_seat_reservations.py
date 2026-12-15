from django.core.management.base import BaseCommand

from seats.services import process_expired_reservations


class Command(BaseCommand):
    help = "释放未及时签到或暂离超时的座位，并登记信用变化。"

    def handle(self, *args, **options):
        process_expired_reservations()
        self.stdout.write(self.style.SUCCESS("座位预约超时检查已完成。"))
