export default function CourseProgress({ passed, total }: { passed: number; total: number }) {
  const percent = total > 0 ? Math.min(100, Math.max(0, passed / total * 100)) : 0;
  return (
    <div className="course-progress" role="progressbar" aria-label="已通过的课程天数" aria-valuenow={passed} aria-valuemin={0} aria-valuemax={Math.max(total, passed)}>
      <span style={{ width: `${percent}%` }} />
    </div>
  );
}
