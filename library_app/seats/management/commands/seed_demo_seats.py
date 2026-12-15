from django.core.management.base import BaseCommand

from seats.models import Seat


class Command(BaseCommand):
    help = "创建明确标记的虚构演示座位数据。"

    def handle(self, *args, **options):
        created = 0
        for floor_number in range(1, 5):
            floor = f"{floor_number}F"
            for row in "ABCDEF":
                for number in range(1, 11):
                    _, was_created = Seat.objects.get_or_create(
                        floor=floor,
                        code=f"{row}{number:02d}",
                        defaults={
                            "zone": "演示样例",
                            "near_window": number in (1, 2, 9, 10),
                            "has_power": number % 2 == 0,
                        },
                    )
                    created += int(was_created)
        self.stdout.write(
            self.style.SUCCESS(f"已创建 {created} 个虚构演示座位，区域均标记为“演示样例”。")
        )
