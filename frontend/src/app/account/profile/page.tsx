'use client';
import ProfileForms from '@/components/account/ProfileForms';

export default function AccountProfilePage() {
  return (
    <div className="stack fade-up">
      <h1 style={{ margin: 0 }}>اطلاعات حساب</h1>
      <ProfileForms />
    </div>
  );
}
