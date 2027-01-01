import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import VisitorActivity from '../components/VisitorActivity';
import { isPublicLanding, referralSource } from '../api/visitorActivity';

afterEach(cleanup);

it('shows bounded anonymous activity with unknown states and refresh', () => {
  const onReload = vi.fn();
  render(<VisitorActivity onReload={onReload} data={{retention_days:7,total_events:1,collection_configured:true,latest_recorded_at:'2026-12-29T06:00:00Z',rows:[
    {visited_at:'2026-12-29T06:00:00Z',path:'/',source:'github.com',country:'KR',network:null},
  ]}} />);
  expect(screen.getByText('github.com')).toBeTruthy();
  expect(screen.getByText('KR')).toBeTruthy();
  expect(screen.getByText('Unknown')).toBeTruthy();
  expect(screen.getByText('2026-12-29 06:00')).toBeTruthy();
  expect(screen.getByText(/not unique people/)).toBeTruthy();
  expect(screen.getByText(/current relay delivery is not verified/)).toBeTruthy();
  expect(screen.getByText(/Last accepted event/)).toBeTruthy();
  expect(screen.getByText(/sleeping backend may miss/)).toBeTruthy();
  fireEvent.click(screen.getByRole('button',{name:'Refresh'}));
  expect(onReload).toHaveBeenCalledOnce();
});

it('distinguishes disabled collection from no traffic', () => {
  render(<VisitorActivity data={{retention_days:7,total_events:0,collection_configured:false,rows:[]}} />);
  expect(screen.getByText(/collector is not configured/)).toBeTruthy();
  expect(screen.getByText(/No public visitor activity/)).toBeTruthy();
});

it('does not equate configured receiver with successful relay delivery', () => {
  render(<VisitorActivity data={{retention_days:7,total_events:0,collection_configured:true,latest_recorded_at:null,rows:[]}} />);
  expect(screen.getByText(/secret mismatch/)).toBeTruthy();
  expect(screen.queryByText(/Last accepted event/)).toBeNull();
  expect(screen.getByText(/No public visitor activity/)).toBeTruthy();
});

it('never sends referrer query, arbitrary subdomain or non-public route', () => {
  const origin = 'https://lexara-top.vercel.app';
  expect(referralSource('https://www.github.com/profile?secret=1',origin)).toBe('github.com');
  expect(referralSource('https://customer.example.invalid/private?email=abc',origin)).toBe('other-external');
  expect(referralSource(origin+'/public',origin)).toBe('direct-or-unknown');
  expect(referralSource('file:///private/file',origin)).toBe('direct-or-unknown');
  const landing={hostname:'lexara-top.vercel.app',pathname:'/',hash:'',search:''};
  expect(isPublicLanding(landing)).toBe(true);
  expect(isPublicLanding({...landing,pathname:'/admin'})).toBe(false);
  expect(isPublicLanding({...landing,hash:'#admin'})).toBe(false);
  expect(isPublicLanding({...landing,search:'?token=secret'})).toBe(false);
  expect(isPublicLanding(landing,true)).toBe(false);
});
