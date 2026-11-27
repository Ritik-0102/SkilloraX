from django.contrib.auth import get_user_model
from django.utils.text import slugify
from rest_framework import serializers
from .models import Course, CourseSection, Enrollment, Lesson, LessonProgress, Payment
from .services import calculate_enrollment_progress

User = get_user_model()


class CourseInstructorSerializer(serializers.ModelSerializer):
    display_name = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ["id", "username", "display_name"]
        read_only_fields = fields

    def get_display_name(self, obj):
        return (obj.display_name or obj.username).strip()


class PublicCourseSerializer(serializers.ModelSerializer):
    instructor = CourseInstructorSerializer(read_only=True)
    difficulty_label = serializers.CharField(source="get_difficulty_level_display", read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        model = Course
        fields = [
            "id",
            "title",
            "slug",
            "short_description",
            "description",
            "instructor",
            "category",
            "difficulty_level",
            "difficulty_label",
            "price",
            "thumbnail_url",
            "duration",
            "prerequisites",
            "learning_outcomes",
            "status",
            "status_label",
            "created_at",
            "updated_at",
            "published_at",
        ]
        read_only_fields = fields


class CourseSerializer(PublicCourseSerializer):
    class Meta(PublicCourseSerializer.Meta):
        fields = PublicCourseSerializer.Meta.fields + ["rejection_reason"]
        read_only_fields = fields


class CourseWriteSerializer(serializers.ModelSerializer):
    slug = serializers.SlugField(max_length=220, required=False, allow_blank=True)
    thumbnail_url = serializers.URLField(max_length=500, required=False, allow_blank=True)
    prerequisites = serializers.CharField(required=False, allow_blank=True)
    learning_outcomes = serializers.CharField(required=False, allow_blank=True)

    class Meta:
        model = Course
        fields = [
            "title",
            "slug",
            "short_description",
            "description",
            "category",
            "difficulty_level",
            "price",
            "thumbnail_url",
            "duration",
            "prerequisites",
            "learning_outcomes",
        ]

    def validate_title(self, value):
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise serializers.ValidationError("Title must be at least 3 characters long.")
        return cleaned

    def validate_short_description(self, value):
        cleaned = value.strip()
        if len(cleaned) < 10:
            raise serializers.ValidationError("Short description must be at least 10 characters long.")
        return cleaned

    def validate_description(self, value):
        cleaned = value.strip()
        if len(cleaned) < 20:
            raise serializers.ValidationError("Description must be at least 20 characters long.")
        return cleaned

    def validate_category(self, value):
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise serializers.ValidationError("Please provide a valid category.")
        return cleaned

    def validate_duration(self, value):
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError("Duration is required.")
        return cleaned

    def validate_slug(self, value):
        cleaned = slugify(value.strip())
        if not cleaned:
            return ""
        qs = Course.objects.filter(slug=cleaned)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("A course with this slug already exists.")
        return cleaned

    def validate_price(self, value):
        if value < 0:
            raise serializers.ValidationError("Price cannot be negative.")
        return value


class AdminRejectCourseSerializer(serializers.Serializer):
    rejection_reason = serializers.CharField(
        required=True,
        allow_blank=False,
        trim_whitespace=True,
        min_length=5,
        max_length=1000,
    )


class LessonSerializer(serializers.ModelSerializer):
    lesson_type_label = serializers.CharField(source="get_lesson_type_display", read_only=True)

    class Meta:
        model = Lesson
        fields = [
            "id",
            "section",
            "title",
            "description",
            "lesson_type",
            "lesson_type_label",
            "content",
            "video_url",
            "resource_url",
            "duration_minutes",
            "order",
            "is_preview",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class LessonPublicSyllabusSerializer(serializers.ModelSerializer):
    """Public syllabus serializer: conceals protected media/content unless is_preview=True."""

    lesson_type_label = serializers.CharField(source="get_lesson_type_display", read_only=True)
    content = serializers.SerializerMethodField()
    video_url = serializers.SerializerMethodField()
    resource_url = serializers.SerializerMethodField()

    class Meta:
        model = Lesson
        fields = [
            "id",
            "section",
            "title",
            "description",
            "lesson_type",
            "lesson_type_label",
            "content",
            "video_url",
            "resource_url",
            "duration_minutes",
            "order",
            "is_preview",
        ]
        read_only_fields = fields

    def get_content(self, obj):
        return obj.content if obj.is_preview else ""

    def get_video_url(self, obj):
        return obj.video_url if obj.is_preview else ""

    def get_resource_url(self, obj):
        return obj.resource_url if obj.is_preview else ""


class LessonWriteSerializer(serializers.ModelSerializer):
    description = serializers.CharField(required=False, allow_blank=True)
    content = serializers.CharField(required=False, allow_blank=True)
    video_url = serializers.URLField(max_length=500, required=False, allow_blank=True)
    resource_url = serializers.URLField(max_length=500, required=False, allow_blank=True)
    duration_minutes = serializers.IntegerField(min_value=0, required=False, default=0)
    order = serializers.IntegerField(min_value=1, required=False)

    class Meta:
        model = Lesson
        fields = [
            "title",
            "description",
            "lesson_type",
            "content",
            "video_url",
            "resource_url",
            "duration_minutes",
            "order",
            "is_preview",
        ]

    def validate_title(self, value):
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise serializers.ValidationError("Lesson title must be at least 2 characters long.")
        return cleaned

    def validate(self, attrs):
        lesson_type = attrs.get(
            "lesson_type",
            self.instance.lesson_type if self.instance else Lesson.LessonType.VIDEO,
        )
        video_url = attrs.get("video_url", self.instance.video_url if self.instance else "")
        content = attrs.get("content", self.instance.content if self.instance else "")
        resource_url = attrs.get("resource_url", self.instance.resource_url if self.instance else "")

        if lesson_type == Lesson.LessonType.VIDEO and not (video_url or "").strip():
            raise serializers.ValidationError({"video_url": "A valid video URL is required for video lessons."})
        if lesson_type == Lesson.LessonType.TEXT and not (content or "").strip():
            raise serializers.ValidationError({"content": "Lesson text content is required for text lessons."})
        if lesson_type == Lesson.LessonType.RESOURCE and not (resource_url or "").strip():
            raise serializers.ValidationError({"resource_url": "A valid resource URL is required for resource lessons."})
        return attrs


class CourseSectionSerializer(serializers.ModelSerializer):
    lessons = LessonSerializer(many=True, read_only=True)

    class Meta:
        model = CourseSection
        fields = ["id", "course", "title", "description", "order", "lessons", "created_at", "updated_at"]
        read_only_fields = fields


class CourseSectionPublicSerializer(serializers.ModelSerializer):
    lessons = LessonPublicSyllabusSerializer(many=True, read_only=True)

    class Meta:
        model = CourseSection
        fields = ["id", "course", "title", "description", "order", "lessons"]
        read_only_fields = fields


class CourseSectionWriteSerializer(serializers.ModelSerializer):
    description = serializers.CharField(required=False, allow_blank=True)
    order = serializers.IntegerField(min_value=1, required=False)

    class Meta:
        model = CourseSection
        fields = ["title", "description", "order"]

    def validate_title(self, value):
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise serializers.ValidationError("Section title must be at least 2 characters long.")
        return cleaned


class SectionReorderSerializer(serializers.Serializer):
    course_id = serializers.IntegerField(min_value=1)
    section_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        allow_empty=False,
    )


class LessonReorderSerializer(serializers.Serializer):
    section_id = serializers.IntegerField(min_value=1)
    lesson_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        allow_empty=False,
    )


class EnrollmentCreateSerializer(serializers.Serializer):
    course_id = serializers.IntegerField(min_value=1)


class EnrollmentSerializer(serializers.ModelSerializer):
    course = PublicCourseSerializer(read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    progress = serializers.SerializerMethodField()

    class Meta:
        model = Enrollment
        fields = [
            "id",
            "course",
            "enrolled_at",
            "status",
            "status_label",
            "completed_at",
            "last_accessed_lesson",
            "progress",
        ]
        read_only_fields = fields

    def get_progress(self, obj):
        return calculate_enrollment_progress(obj)


class LessonCompleteSerializer(serializers.Serializer):
    is_completed = serializers.BooleanField(default=True)


PAYMENT_DISPLAY_STATUS = {
    Payment.Status.CREATED: "Processing",
    Payment.Status.AUTHORIZED: "Processing",
    Payment.Status.CAPTURED: "Successful",
    Payment.Status.FAILED: "Failed",
    Payment.Status.REFUNDED: "Refunded",
}


class PaymentOrderCreateSerializer(serializers.Serializer):
    course_id = serializers.IntegerField(min_value=1)


class PaymentVerifySerializer(serializers.Serializer):
    razorpay_order_id = serializers.CharField(max_length=100, trim_whitespace=True)
    razorpay_payment_id = serializers.CharField(max_length=100, trim_whitespace=True)
    razorpay_signature = serializers.CharField(max_length=256, trim_whitespace=True)


class PaymentHistorySerializer(serializers.ModelSerializer):
    course = serializers.SerializerMethodField()
    course_title = serializers.CharField(source="course.title", read_only=True)
    enrollment_id = serializers.IntegerField(read_only=True)
    display_status = serializers.SerializerMethodField()
    transaction_reference = serializers.SerializerMethodField()
    payment_date = serializers.SerializerMethodField()

    class Meta:
        model = Payment
        fields = [
            "id",
            "course",
            "course_title",
            "enrollment_id",
            "razorpay_order_id",
            "razorpay_payment_id",
            "transaction_reference",
            "amount",
            "currency",
            "status",
            "display_status",
            "receipt",
            "failure_reason",
            "payment_date",
            "created_at",
            "paid_at",
        ]
        read_only_fields = fields

    def get_course(self, obj):
        return {
            "id": obj.course_id,
            "title": obj.course.title,
            "slug": obj.course.slug,
            "category": obj.course.category,
        }

    def get_display_status(self, obj):
        return PAYMENT_DISPLAY_STATUS.get(obj.status, obj.get_status_display())

    def get_transaction_reference(self, obj):
        return obj.razorpay_payment_id or obj.razorpay_order_id

    def get_payment_date(self, obj):
        return obj.paid_at or obj.created_at


class AdminPaymentTransactionSerializer(PaymentHistorySerializer):
    learner = serializers.SerializerMethodField()

    class Meta(PaymentHistorySerializer.Meta):
        fields = PaymentHistorySerializer.Meta.fields + ["learner"]
        read_only_fields = fields

    def get_learner(self, obj):
        return {
            "id": obj.learner_id,
            "username": obj.learner.username,
            "email": obj.learner.email,
            "display_name": (obj.learner.display_name or obj.learner.username).strip(),
        }


class InstructorStudentSerializer(serializers.ModelSerializer):
    student_name = serializers.SerializerMethodField()
    student_email = serializers.EmailField(source="learner.email", read_only=True)
    student = serializers.SerializerMethodField()
    course_title = serializers.CharField(source="course.title", read_only=True)
    course = serializers.SerializerMethodField()
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    progress = serializers.SerializerMethodField()
    progress_percentage = serializers.SerializerMethodField()

    class Meta:
        model = Enrollment
        fields = [
            "id",
            "student_name",
            "student_email",
            "student",
            "course_title",
            "course",
            "enrolled_at",
            "status",
            "status_label",
            "completed_at",
            "progress_percentage",
            "progress",
        ]
        read_only_fields = fields

    def _get_progress(self, obj):
        cache = getattr(obj, "_cached_progress", None)
        if cache is None:
            cache = calculate_enrollment_progress(obj)
            obj._cached_progress = cache
        return cache

    def get_student_name(self, obj):
        return (obj.learner.display_name or obj.learner.username).strip()

    def get_student(self, obj):
        return {
            "id": obj.learner_id,
            "username": obj.learner.username,
            "display_name": (obj.learner.display_name or obj.learner.username).strip(),
            "email": obj.learner.email,
        }

    def get_course(self, obj):
        return {
            "id": obj.course_id,
            "title": obj.course.title,
            "slug": obj.course.slug,
            "category": obj.course.category,
        }

    def get_progress(self, obj):
        return self._get_progress(obj)

    def get_progress_percentage(self, obj):
        return self._get_progress(obj)["progress_percentage"]
