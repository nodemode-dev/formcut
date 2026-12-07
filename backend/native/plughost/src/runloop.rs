//! Timers and file descriptors a plugin's editor asks the host to watch (CLAP timer-support and posix-fd-support,
//! VST3's Linux IRunLoop), served from the editor window's event loop. All on the main thread.

use std::cell::RefCell;
use std::rc::Rc;
use std::time::{Duration, Instant};

#[cfg(unix)]
pub const READ: u32 = 1;
#[cfg(unix)]
pub const WRITE: u32 = 2;
#[cfg(unix)]
pub const ERROR: u32 = 4;

type TimerFn = Box<dyn FnMut(u64)>;
type FdFn = Box<dyn FnMut(i32, u32)>;

struct Timer {
    id: u64,
    period: Duration,
    next: Instant,
    callback: Option<TimerFn>,
}

struct Watch {
    id: u64,
    fd: i32,
    flags: u32,
    callback: Option<FdFn>,
}

#[derive(Default)]
struct Inner {
    timers: Vec<Timer>,
    watches: Vec<Watch>,
    next_id: u64,
}

#[derive(Clone, Default)]
pub struct RunLoop {
    inner: Rc<RefCell<Inner>>,
}

impl RunLoop {
    pub fn add_timer(&self, period: Duration, callback: TimerFn) -> u64 {
        let mut inner = self.inner.borrow_mut();
        inner.next_id += 1;
        let id = inner.next_id;
        let period = period.max(Duration::from_millis(1));
        inner.timers.push(Timer { id, period, next: Instant::now() + period, callback: Some(callback) });
        id
    }

    pub fn remove_timer(&self, id: u64) -> bool {
        let mut inner = self.inner.borrow_mut();
        let before = inner.timers.len();
        inner.timers.retain(|timer| timer.id != id);
        inner.timers.len() != before
    }

    pub fn add_fd(&self, fd: i32, flags: u32, callback: FdFn) -> u64 {
        let mut inner = self.inner.borrow_mut();
        inner.next_id += 1;
        let id = inner.next_id;
        inner.watches.push(Watch { id, fd, flags, callback: Some(callback) });
        id
    }

    pub fn modify_fd(&self, fd: i32, flags: u32) -> bool {
        let mut inner = self.inner.borrow_mut();
        match inner.watches.iter_mut().find(|watch| watch.fd == fd) {
            Some(watch) => {
                watch.flags = flags;
                true
            }
            None => false,
        }
    }

    pub fn remove_fd(&self, fd: i32) -> bool {
        let mut inner = self.inner.borrow_mut();
        let before = inner.watches.len();
        inner.watches.retain(|watch| watch.fd != fd);
        inner.watches.len() != before
    }

    pub fn remove_fd_id(&self, id: u64) {
        self.inner.borrow_mut().watches.retain(|watch| watch.id != id);
    }

    /// When the next timer is due, so the event loop sleeps no longer than that.
    pub fn next_deadline(&self) -> Option<Instant> {
        self.inner.borrow().timers.iter().map(|timer| timer.next).min()
    }

    pub fn has_fds(&self) -> bool {
        !self.inner.borrow().watches.is_empty()
    }

    /// Runs every timer that is due and every descriptor that is ready. A callback may add or remove timers and
    /// descriptors: each is taken out of the list while it runs and put back only if it is still registered.
    pub fn dispatch(&self) {
        let now = Instant::now();
        let due: Vec<u64> = self.inner.borrow().timers.iter().filter(|timer| timer.next <= now).map(|timer| timer.id).collect();
        for id in due {
            let taken = {
                let mut inner = self.inner.borrow_mut();
                inner.timers.iter_mut().find(|timer| timer.id == id).and_then(|timer| {
                    timer.next = now + timer.period;
                    timer.callback.take()
                })
            };
            if let Some(mut callback) = taken {
                callback(id);
                let mut inner = self.inner.borrow_mut();
                if let Some(timer) = inner.timers.iter_mut().find(|timer| timer.id == id) {
                    timer.callback = Some(callback);
                }
            }
        }
        for (id, fd, ready) in self.ready() {
            let taken = {
                let mut inner = self.inner.borrow_mut();
                inner.watches.iter_mut().find(|watch| watch.id == id).and_then(|watch| watch.callback.take())
            };
            if let Some(mut callback) = taken {
                callback(fd, ready);
                let mut inner = self.inner.borrow_mut();
                if let Some(watch) = inner.watches.iter_mut().find(|watch| watch.id == id) {
                    watch.callback = Some(callback);
                }
            }
        }
    }

    #[cfg(unix)]
    fn ready(&self) -> Vec<(u64, i32, u32)> {
        let watched: Vec<(u64, i32, u32)> = self.inner.borrow().watches.iter().map(|w| (w.id, w.fd, w.flags)).collect();
        if watched.is_empty() {
            return Vec::new();
        }
        let mut polls: Vec<libc::pollfd> = watched
            .iter()
            .map(|&(_, fd, flags)| libc::pollfd {
                fd,
                events: (if flags & READ != 0 { libc::POLLIN } else { 0 }) | (if flags & WRITE != 0 { libc::POLLOUT } else { 0 }),
                revents: 0,
            })
            .collect();
        // SAFETY: the array is valid for its length and the descriptors are the plugin's to keep open.
        let count = unsafe { libc::poll(polls.as_mut_ptr(), polls.len() as libc::nfds_t, 0) };
        if count <= 0 {
            return Vec::new();
        }
        watched
            .iter()
            .zip(polls.iter())
            .filter(|(_, poll)| poll.revents != 0)
            .map(|(&(id, fd, _), poll)| {
                let mut ready = 0;
                if poll.revents & libc::POLLIN != 0 {
                    ready |= READ;
                }
                if poll.revents & libc::POLLOUT != 0 {
                    ready |= WRITE;
                }
                if poll.revents & (libc::POLLERR | libc::POLLHUP | libc::POLLNVAL) != 0 {
                    ready |= ERROR;
                }
                (id, fd, ready)
            })
            .collect()
    }

    #[cfg(not(unix))]
    fn ready(&self) -> Vec<(u64, i32, u32)> {
        Vec::new()
    }
}
