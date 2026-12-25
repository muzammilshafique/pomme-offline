#!/usr/bin/env python3
"""Idempotently apply Pomme Offline downstream modifications to an upstream Pomme checkout.

This script is executed both when preparing the downstream repository tree and inside
GitHub Actions against a freshly fetched upstream release tag (and submodules).

Responsibilities:
1. Reuse Pomme's existing offline development support in optimized `--release` builds so
   desktop launches never block behind mandatory Microsoft sign-in, while supporting
   CLI `--username` flags, an in-menu Offline Username editor persisted in `options.json`,
   singleplayer (SteelMC), offline-mode multiplayer, and full Microsoft OAuth sign-in for
   online-mode servers.
2. Disable upstream auto-updates (`PommeMC/Client`) and isolate Windows Inno Setup `AppId`
   and install directory so upstream releases/installers can never overwrite the downstream
   client.
3. Preserve GPL-3.0 and AGPL-3.0 licensing and upstream attribution (`LICENSE`,
   `LICENSE-AGPL-3.0`, `THIRD_PARTY_LICENSES.md`) and verify no proprietary Minecraft
   assets are bundled.
"""

from __future__ import annotations

import argparse
import datetime as dt
import shutil
import sys
from pathlib import Path

DOWNSTREAM_MARKER = "Pomme Offline Downstream Notice"
DOWNSTREAM_APP_ID = "{{7B4E62D1-3F9A-4D8E-9C12-8A45B7E91F03}"


class PatchError(RuntimeError):
    """Raised when an upstream anchor is missing and the patched form is not already present."""


def replace_once(path: Path, old: str, new: str, label: str) -> bool:
    """Replace `old` with `new` in `path` once, or no-op if `new` is already present."""
    text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    if new in text:
        return False
    count = text.count(old)
    if count != 1:
        raise PatchError(
            f"{path}: expected exactly 1 match for {label!r}, found {count}. "
            "Upstream changed; refusing to build a partially patched release."
        )
    path.write_text(text.replace(old, new, 1), encoding="utf-8")
    return True


def patch_pomme_install(root: Path) -> None:
    path = root / "pomme-install" / "src" / "client.rs"
    replace_once(
        path,
        'const RELEASES_URL: &str = "https://api.github.com/repos/PommeMC/Client/releases?per_page=30";',
        'const RELEASES_URL: Option<&str> = option_env!("POMME_UPDATES_URL");',
        "pomme-install RELEASES_URL constant",
    )
    replace_once(
        path,
        """pub async fn latest_release(http: &reqwest::Client, channel: Channel) -> Result<Release, String> {
    let releases: Vec<Release> = get(http, RELEASES_URL)
        .await?
        .json()
        .await
        .map_err(|e| e.to_string())?;
    newest(releases, channel).ok_or_else(|| "No client release found".to_owned())
}""",
        """pub async fn latest_release(http: &reqwest::Client, channel: Channel) -> Result<Release, String> {
    let Some(url) = RELEASES_URL else {
        return Err("Upstream auto-updates are disabled in Pomme Offline".to_owned());
    };
    let releases: Vec<Release> = get(http, url)
        .await?
        .json()
        .await
        .map_err(|e| e.to_string())?;
    newest(releases, channel).ok_or_else(|| "No client release found".to_owned())
}""",
        "pomme-install latest_release guard",
    )
    replace_once(
        path,
        """    #[test]
    fn newer_compares_the_release_core() {""",
        """    #[tokio::test]
    async fn upstream_auto_updates_are_disabled_by_default() {
        let http = reqwest::Client::new();
        let err = latest_release(&http, Channel::Stable).await.err();
        assert!(
            err.as_deref()
                .is_some_and(|msg| msg.contains("disabled in Pomme Offline")),
            "unexpected result: {err:?}"
        );
    }

    #[test]
    fn newer_compares_the_release_core() {""",
        "pomme-install updater unit test",
    )


def patch_update_rs(root: Path) -> None:
    path = root / "pomme-client" / "src" / "update.rs"
    replace_once(
        path,
        """/// This build's version for display, or "dev" for one that wasn't published.
pub fn version() -> &'static str {
    static VERSION: OnceLock<String> = OnceLock::new();
    VERSION.get_or_init(|| {
        RELEASE
            .and_then(client::Build::parse)
            .map_or_else(|| "dev".to_owned(), |build| build.to_string())
    })
}

/// Whether this launch checks for a newer build: only a published one's.
pub fn enabled(args: &crate::LaunchArgs) -> bool {
    RELEASE.is_some() && cfg!(not(mobile)) && wanted(args)
}""",
        """/// This build's version for display, marked `-offline` for downstream builds.
pub fn version() -> &'static str {
    static VERSION: OnceLock<String> = OnceLock::new();
    VERSION.get_or_init(|| {
        RELEASE.and_then(client::Build::parse).map_or_else(
            || "dev-offline".to_owned(),
            |build| format!("{build}-offline"),
        )
    })
}

/// Whether this launch checks for a newer build: disabled unless an explicit
/// downstream `POMME_UPDATES_URL` was compiled in, preventing upstream
/// releases from ever overwriting the downstream client.
pub fn enabled(args: &crate::LaunchArgs) -> bool {
    RELEASE.is_some()
        && option_env!("POMME_UPDATES_URL").is_some()
        && cfg!(not(mobile))
        && wanted(args)
}""",
        "pomme-client update::version and update::enabled",
    )
    replace_once(
        path,
        """    #[test]
    fn a_launch_can_turn_the_update_off() {""",
        """    #[test]
    fn downstream_builds_never_auto_update_from_upstream() {
        let args = crate::LaunchArgs::from_words("").unwrap();
        assert!(!enabled(&args));
        assert!(version().ends_with("-offline"));
    }

    #[test]
    fn a_launch_can_turn_the_update_off() {""",
        "pomme-client update unit test",
    )


def patch_lib_and_app(root: Path) -> None:
    lib_rs = root / "pomme-client" / "src" / "lib.rs"
    replace_once(
        lib_rs,
        """    let (user, require_account) = UserData::for_launch(
        args.username,
        args.uuid,
        args.access_token,
        cfg!(not(debug_assertions)),
        cfg!(mobile),
    );""",
        """    let cli_account =
        args.username.is_some() || args.uuid.is_some() || args.access_token.is_some();
    let launch_username = args
        .username
        .or_else(|| ui::menu::saved_offline_username(&data_dirs.game_dir));
    let restore_microsoft =
        !cli_account && ui::menu::should_restore_microsoft_account(&data_dirs.game_dir);

    let (user, require_account) = UserData::for_launch(
        launch_username,
        args.uuid,
        args.access_token,
        false,
        cfg!(mobile),
    );""",
        "pomme-client lib.rs offline launch support",
    )
    replace_once(
        lib_rs,
        """    if require_account {
        app.require_account();
    }""",
        """    if require_account {
        app.require_account();
    } else if restore_microsoft {
        app.restore_saved_account();
    }""",
        "pomme-client lib.rs optional Microsoft account restore",
    )

    app_rs = root / "pomme-client" / "src" / "app" / "mod.rs"
    replace_once(
        app_rs,
        """    pub fn require_account(&mut self) {
        self.core
            .menu
            .require_account(&self.core.input.key_bindings);
        self.core.menu.restore_account();
    }""",
        """    pub fn require_account(&mut self) {
        self.core
            .menu
            .require_account(&self.core.input.key_bindings);
        self.core.menu.restore_account();
    }

    /// Restores a previously signed-in Microsoft account in the background
    /// without locking the menu behind mandatory sign-in.
    pub fn restore_saved_account(&mut self) {
        self.core.menu.restore_account();
    }""",
        "pomme-client App::restore_saved_account",
    )


def patch_menu_and_account(root: Path) -> None:
    options_rs = root / "pomme-client" / "src" / "ui" / "menu" / "options.rs"
    replace_once(
        options_rs,
        """        // Phones and tablets don't update themselves (`update::enabled`).
        if cfg!(not(mobile)) {
            rows.push(OptRow::PairLeft("Updates..."));
        }""",
        """        // Phones, tablets, and downstream offline builds don't self-update from upstream.
        if cfg!(not(mobile)) && option_env!("POMME_UPDATES_URL").is_some() {
            rows.push(OptRow::PairLeft("Updates..."));
        }""",
        "options.rs hide inapplicable upstream Updates menu",
    )

    servers_rs = root / "pomme-client" / "src" / "ui" / "menu" / "servers.rs"
    replace_once(
        servers_rs,
        """            TextTarget::WorldName => &mut self.world_name,
            TextTarget::WorldSeed => &mut self.world_seed,
        }
    }""",
        """            TextTarget::WorldName => &mut self.world_name,
            TextTarget::WorldSeed => &mut self.world_seed,
            TextTarget::OfflineName => &mut self.offline_name_field,
        }
    }""",
        "servers.rs field_mut OfflineName",
    )
    replace_once(
        servers_rs,
        """            TextTarget::WorldName => &self.world_name,
            TextTarget::WorldSeed => &self.world_seed,
        }
    }""",
        """            TextTarget::WorldName => &self.world_name,
            TextTarget::WorldSeed => &self.world_seed,
            TextTarget::OfflineName => &self.offline_name_field,
        }
    }""",
        "servers.rs field_ref OfflineName",
    )
    replace_once(
        servers_rs,
        """            (Screen::EditWorld(_), 0) => Some(TextTarget::WorldName),
            _ => None,""",
        """            (Screen::EditWorld(_), 0) => Some(TextTarget::WorldName),
            (Screen::Account, 0) => Some(TextTarget::OfflineName),
            _ => None,""",
        "servers.rs focus_target Account OfflineName",
    )
    replace_once(
        servers_rs,
        """pub(super) enum TextTarget {
    EditName,
    EditAddress,
    PackSearch,
    DebugSearch,
    AddFriend,
    WorldSearch,
    WorldName,
    WorldSeed,
}""",
        """pub(super) enum TextTarget {
    EditName,
    EditAddress,
    PackSearch,
    DebugSearch,
    AddFriend,
    WorldSearch,
    WorldName,
    WorldSeed,
    OfflineName,
}""",
        "servers.rs TextTarget::OfflineName",
    )

    menu_mod = root / "pomme-client" / "src" / "ui" / "menu" / "mod.rs"
    replace_once(
        menu_mod,
        """    /// The Direct Connect address, as it was when the screen last closed.
    #[serde(default)]
    last_server: String,
}""",
        """    /// The Direct Connect address, as it was when the screen last closed.
    #[serde(default)]
    last_server: String,
    /// Persistent local username for offline/singleplayer sessions.
    #[serde(default)]
    offline_username: Option<String>,
    /// Whether the user chose to stay signed in with a Microsoft account.
    #[serde(default)]
    restore_microsoft_account: bool,
}""",
        "menu/mod.rs Settings offline fields",
    )
    replace_once(
        menu_mod,
        """            japanese_glyph_variants: default_japanese_glyph_variants(),
            last_server: String::new(),
        }
    }
}""",
        """            japanese_glyph_variants: default_japanese_glyph_variants(),
            last_server: String::new(),
            offline_username: None,
            restore_microsoft_account: false,
        }
    }
}""",
        "menu/mod.rs Settings::default offline fields",
    )
    replace_once(
        menu_mod,
        """pub(crate) fn saved_chunk_detail(game_dir: &Path) -> u32 {
    load_settings(game_dir).chunk_detail
}""",
        """pub(crate) fn saved_chunk_detail(game_dir: &Path) -> u32 {
    load_settings(game_dir).chunk_detail
}

pub(crate) fn saved_offline_username(game_dir: &Path) -> Option<String> {
    load_settings(game_dir)
        .offline_username
        .filter(|name| is_valid_offline_username(name))
}

pub(crate) fn should_restore_microsoft_account(game_dir: &Path) -> bool {
    load_settings(game_dir).restore_microsoft_account
}

pub(crate) fn is_valid_offline_username(name: &str) -> bool {
    let trimmed = name.trim();
    (1..=MAX_FRIEND).contains(&trimmed.len()) && trimmed.bytes().all(|b| (33..127).contains(&b))
}""",
        "menu/mod.rs saved_offline_username helpers",
    )
    replace_once(
        menu_mod,
        """    Account {
        account: Option<pomme_auth::AuthAccount>,
        by_player: bool,
    },""",
        """    Account {
        account: Option<pomme_auth::AuthAccount>,
        by_player: bool,
    },
    /// Switch to a local offline username (saved in options).
    OfflineUsername(String),""",
        "menu/mod.rs MenuAction::OfflineUsername",
    )
    replace_once(
        menu_mod,
        """    pack_search: TextFieldState,
    debug_search: TextFieldState,
}""",
        """    pack_search: TextFieldState,
    debug_search: TextFieldState,
    offline_username: Option<String>,
    restore_microsoft_account: bool,
    offline_name_field: TextFieldState,
}""",
        "menu/mod.rs MainMenu offline fields",
    )
    replace_once(
        menu_mod,
        """        let settings = load_settings(game_dir);
        *key_bindings = settings.key_bindings;
        let mut menu = Self {""",
        """        let settings = load_settings(game_dir);
        *key_bindings = settings.key_bindings;
        let mut offline_name_field = TextFieldState::new(MAX_FRIEND);
        offline_name_field.set_value(&username, f32::INFINITY, &|_| 0.0);
        let mut menu = Self {""",
        "menu/mod.rs MainMenu::new offline_name_field init",
    )
    replace_once(
        menu_mod,
        """            pack_search: TextFieldState::new(MAX_SEARCH),
            debug_search: TextFieldState::new(MAX_SEARCH),
        };""",
        """            pack_search: TextFieldState::new(MAX_SEARCH),
            debug_search: TextFieldState::new(MAX_SEARCH),
            offline_username: settings.offline_username,
            restore_microsoft_account: settings.restore_microsoft_account,
            offline_name_field,
        };""",
        "menu/mod.rs MainMenu::new offline fields struct literal",
    )
    replace_once(
        menu_mod,
        """        self.username = username;
        self.access_token = access_token;
        if self.account_gated() {
            self.set_screen(Screen::Account, key_bindings);
        }
    }""",
        """        self.username = username;
        self.access_token = access_token;
        if self.account_gated() {
            self.set_screen(Screen::Account, key_bindings);
        }
    }

    pub(crate) fn preferred_offline_username(&self) -> Option<String> {
        self.offline_username
            .clone()
            .filter(|name| is_valid_offline_username(name))
    }

    pub(crate) fn set_microsoft_signed_in(
        &mut self,
        signed_in: bool,
        key_bindings: &KeyBindings,
    ) {
        self.restore_microsoft_account = signed_in;
        self.save_settings(key_bindings);
    }

    pub(crate) fn save_offline_username(
        &mut self,
        username: String,
        key_bindings: &KeyBindings,
    ) {
        self.offline_username = Some(username.clone());
        self.restore_microsoft_account = false;
        self.offline_name_field
            .set_value(&username, f32::INFINITY, &|_| 0.0);
        self.save_settings(key_bindings);
    }""",
        "menu/mod.rs MainMenu offline persistence methods",
    )
    replace_once(
        menu_mod,
        """                japanese_glyph_variants: self.japanese_glyph_variants,
                last_server: self.last_mp_ip.clone(),
            },""",
        """                japanese_glyph_variants: self.japanese_glyph_variants,
                last_server: self.last_mp_ip.clone(),
                offline_username: self.offline_username.clone(),
                restore_microsoft_account: self.restore_microsoft_account,
            },""",
        "menu/mod.rs save_settings offline fields",
    )
    replace_once(
        menu_mod,
        """    pub fn build(
        &mut self,
        screen_w: f32,
        screen_h: f32,
        input: &MenuInput,
        key_bindings: &mut KeyBindings,
        text_width_fn: impl Fn(&str, f32) -> f32,
    ) -> MainMenuResult {
        match self.screen {""",
        """    pub fn build(
        &mut self,
        screen_w: f32,
        screen_h: f32,
        input: &MenuInput,
        key_bindings: &mut KeyBindings,
        text_width_fn: impl Fn(&str, f32) -> f32,
    ) -> MainMenuResult {
        if let Some(action) = self.take_completed_sign_in(key_bindings) {
            let mut result = empty_result();
            result.action = action;
            return result;
        }
        match self.screen {""",
        "menu/mod.rs poll background Microsoft sign-in completion",
    )
    replace_once(
        menu_mod,
        """            Screen::Account => self.build_account(screen_w, screen_h, input, key_bindings),""",
        """            Screen::Account => {
                self.build_account(screen_w, screen_h, input, &text_width_fn, key_bindings)
            }""",
        "menu/mod.rs pass text_width_fn to build_account",
    )

    in_menu_rs = root / "pomme-client" / "src" / "app" / "phases" / "in_menu.rs"
    replace_once(
        in_menu_rs,
        """        MenuAction::Account { account, by_player } => {
            if account.is_none() {
                core.menu.forget_account(&core.user.uuid);
            }
            core.user = match &account {
                Some(account) => crate::user::UserData::from_account(account),
                None => {
                    crate::user::UserData::from_args(Some(core.user.username.clone()), None, None)
                }
            };""",
        """        MenuAction::Account { account, by_player } => {
            if account.is_none() {
                core.menu.forget_account(&core.user.uuid);
            }
            core.menu
                .set_microsoft_signed_in(account.is_some(), &core.input.key_bindings);
            core.user = match &account {
                Some(account) => crate::user::UserData::from_account(account),
                None => crate::user::UserData::from_args(
                    core.menu.preferred_offline_username(),
                    None,
                    None,
                ),
            };""",
        "in_menu.rs MenuAction::Account persistence",
    )
    replace_once(
        in_menu_rs,
        """        MenuAction::Quit => {
            return MenuUpdateResult::Quit;
        }""",
        """        MenuAction::OfflineUsername(username) => {
            core.menu
                .save_offline_username(username.clone(), &core.input.key_bindings);
            core.user = crate::user::UserData::from_args(Some(username), None, None);
            core.menu.set_account(
                core.user.username.clone(),
                None,
                &core.input.key_bindings,
            );
            gfx.renderer
                .load_player_skin(&core.user, core.resources(), &core.tokio_rt);
            core.menu.set_player_face(None);
        }
        MenuAction::Quit => {
            return MenuUpdateResult::Quit;
        }""",
        "in_menu.rs MenuAction::OfflineUsername handler",
    )

    account_rs = root / "pomme-client" / "src" / "ui" / "menu" / "account.rs"
    replace_once(
        account_rs,
        """    pub(super) fn open_account(&mut self, key_bindings: &KeyBindings) {
        self.cancel_sign_in();
        self.set_screen(Screen::Account, key_bindings);
    }""",
        """    pub(super) fn open_account(&mut self, key_bindings: &KeyBindings) {
        self.cancel_sign_in();
        if self.access_token.is_none() {
            self.offline_name_field
                .set_value(&self.username, f32::INFINITY, &|_| 0.0);
        }
        self.set_screen(Screen::Account, key_bindings);
    }

    pub(super) fn take_completed_sign_in(
        &mut self,
        key_bindings: &KeyBindings,
    ) -> Option<MenuAction> {
        if !matches!(*self.sign_in.read(), SignIn::Done { .. }) {
            return None;
        }
        let SignIn::Done { account, by_player } = std::mem::take(&mut *self.sign_in.write()) else {
            unreachable!()
        };
        self.sign_in_task = None;
        if matches!(self.screen, Screen::Account) {
            self.set_screen(Screen::Main, key_bindings);
        }
        Some(MenuAction::Account {
            account: Some(account),
            by_player,
        })
    }""",
        "account.rs open_account and take_completed_sign_in",
    )
    replace_once(
        account_rs,
        """    pub(super) fn build_account(
        &mut self,
        screen_w: f32,
        screen_h: f32,
        input: &MenuInput,
        key_bindings: &KeyBindings,
    ) -> MainMenuResult {
        let gated = self.account_gated();
        let leave = if gated { "Quit" } else { "Back" };
        if input.escape && !gated {
            self.close_account(key_bindings);
            return empty_result();
        }
        if matches!(*self.sign_in.read(), SignIn::Done { .. }) {
            let SignIn::Done { account, by_player } = std::mem::take(&mut *self.sign_in.write())
            else {
                unreachable!()
            };
            self.sign_in_task = None;
            self.set_screen(Screen::Main, key_bindings);
            let mut result = empty_result();
            result.action = MenuAction::Account {
                account: Some(account),
                by_player,
            };
            return result;
        }

        let (lines, code, buttons): (Vec<String>, Option<String>, Vec<&str>) =
            match (&self.access_token, &*self.sign_in.read()) {
                (Some(_), _) => (
                    vec![format!("Signed in as {}", self.username)],
                    None,
                    vec!["Sign Out", "Back"],
                ),
                (None, SignIn::Idle) if gated => (
                    vec![
                        "Pomme needs a Minecraft account.".into(),
                        "Sign in with the Microsoft account that owns Minecraft.".into(),
                    ],
                    None,
                    vec!["Sign In", leave],
                ),
                (None, SignIn::Idle) => (
                    vec!["Sign in with a Microsoft account to join online servers.".into()],
                    None,
                    vec!["Sign In", leave],
                ),
                (None, SignIn::Requesting) => {
                    (vec!["Contacting Microsoft...".into()], None, vec!["Cancel"])
                }
                (None, SignIn::Browser(_)) => (
                    vec![
                        "Finish signing in in your browser.".into(),
                        "Pomme will continue once you're done.".into(),
                    ],
                    None,
                    vec!["Open Again", "Cancel"],
                ),
                (None, SignIn::Code(code)) => (
                    vec![format!(
                        "Go to {} and enter this code:",
                        code.verification_uri
                    )],
                    Some(code.user_code.clone()),
                    // TODO: Android's clipboard, through JNI; `set_clipboard`
                    // can't copy there yet.
                    if cfg!(target_os = "android") {
                        vec!["Open Link", "Cancel"]
                    } else {
                        vec!["Open Link", "Copy Code", "Cancel"]
                    },
                ),
                (None, SignIn::Failed(reason)) => (
                    vec!["Sign-in failed:".into(), reason.clone()],
                    None,
                    vec!["Try Again", leave],
                ),
                (None, SignIn::Done { .. }) => unreachable!("handled above"),
            };

        let gs = self.gui_scale(screen_w, screen_h);
        let fs = common::FONT_SIZE * gs;
        let code_fs = fs * CODE_SCALE;
        let btn_h = common::BTN_H * gs;
        let gap = BTN_GAP * gs;
        let n = buttons.len() as f32;
        // Narrower than usual where the row wouldn't fit the window.
        let btn_w = ((screen_w - (n + 1.0) * gap) / n).min(ACCOUNT_BTN_W * gs);
        let spacing = 8.0 * gs;
        let cx = common::gui_half_width(screen_w, gs);
        let code_h = code.as_ref().map_or(0.0, |_| code_fs + spacing);
        let column_h = (fs + spacing) * lines.len() as f32 + code_h + 2.0 * spacing + btn_h;
        let mut y = common::gui_centered(screen_h, column_h / gs, gs);

        let mut elements = vec![MenuElement::BlurBackground];
        let mut any_hovered = false;
        for line in lines {
            elements.push(MenuElement::Text {
                x: cx,
                y,
                text: line,
                scale: fs,
                color: WHITE,
                centered: true,
            });
            y += fs + spacing;
        }
        if let Some(code) = code {
            elements.push(MenuElement::Text {
                x: cx,
                y,
                text: code,
                scale: code_fs,
                color: WHITE,
                centered: true,
            });
            y += code_fs + spacing;
        }
        y += 2.0 * spacing;

        self.focus_advance(input);
        let mut ctx = self.make_focus_ctx(input);
        let mut pressed = None;
        let row_x = common::gui_centered(screen_w, (n * btn_w + (n - 1.0) * gap) / gs, gs);
        for (i, label) in buttons.into_iter().enumerate() {
            let x = row_x + (i as f32) * (btn_w + gap);
            if push_button_f(
                &mut elements,
                &mut ctx,
                &mut any_hovered,
                input.cursor,
                input.clicked,
                x,
                y,
                btn_w,
                btn_h,
                gs,
                label,
                true,
            ) {
                pressed = Some(label);
            }
        }
        self.finish_focus(&ctx);

        let mut action = MenuAction::None;
        match pressed {
            Some("Sign In" | "Try Again") => self.start_sign_in(),
            Some("Open Again") => {
                if let SignIn::Browser(url) = &*self.sign_in.read() {
                    crate::util::open_url(url);
                }
            }
            Some("Copy Code") => {
                if let SignIn::Code(code) = &*self.sign_in.read() {
                    common::set_clipboard(&code.user_code);
                }
            }
            Some("Open Link") => {
                if let SignIn::Code(code) = &*self.sign_in.read() {
                    crate::util::open_url(&code.verification_uri);
                }
            }
            Some("Sign Out") => {
                action = MenuAction::Account {
                    account: None,
                    by_player: true,
                }
            }
            Some("Cancel") => self.cancel_sign_in(),
            Some("Back") => self.close_account(key_bindings),
            Some("Quit") => action = MenuAction::Quit,
            _ => {}
        }

        MainMenuResult {
            elements,
            action,
            cursor_pointer: any_hovered,
            clicked_button: (input.clicked && any_hovered) || ctx.fired,
        }
    }""",
        """    pub(super) fn build_account(
        &mut self,
        screen_w: f32,
        screen_h: f32,
        input: &MenuInput,
        text_width_fn: &dyn Fn(&str, f32) -> f32,
        key_bindings: &KeyBindings,
    ) -> MainMenuResult {
        let gated = self.account_gated();
        let leave = if gated { "Quit" } else { "Back" };
        if input.escape && !gated {
            self.close_account(key_bindings);
            return empty_result();
        }
        if let Some(action) = self.take_completed_sign_in(key_bindings) {
            let mut result = empty_result();
            result.action = action;
            return result;
        }

        let show_offline_field = !gated
            && self.access_token.is_none()
            && matches!(*self.sign_in.read(), SignIn::Idle | SignIn::Failed(_));

        let (lines, code, buttons): (Vec<String>, Option<String>, Vec<&str>) =
            match (&self.access_token, &*self.sign_in.read()) {
                (Some(_), _) => (
                    vec![format!("Signed in as {}", self.username)],
                    None,
                    vec!["Sign Out", "Back"],
                ),
                (None, SignIn::Idle) if gated => (
                    vec![
                        "Pomme needs a Minecraft account.".into(),
                        "Sign in with the Microsoft account that owns Minecraft.".into(),
                    ],
                    None,
                    vec!["Sign In", leave],
                ),
                (None, SignIn::Idle) => (
                    vec![
                        format!("Playing offline as {}", self.username),
                        "Set a local username below, or sign in with Microsoft for online servers."
                            .into(),
                    ],
                    None,
                    vec!["Set Username", "Sign In", leave],
                ),
                (None, SignIn::Requesting) => {
                    (vec!["Contacting Microsoft...".into()], None, vec!["Cancel"])
                }
                (None, SignIn::Browser(_)) => (
                    vec![
                        "Finish signing in in your browser.".into(),
                        "Pomme will continue once you're done.".into(),
                    ],
                    None,
                    vec!["Open Again", "Cancel"],
                ),
                (None, SignIn::Code(code)) => (
                    vec![format!(
                        "Go to {} and enter this code:",
                        code.verification_uri
                    )],
                    Some(code.user_code.clone()),
                    // TODO: Android's clipboard, through JNI; `set_clipboard`
                    // can't copy there yet.
                    if cfg!(target_os = "android") {
                        vec!["Open Link", "Cancel"]
                    } else {
                        vec!["Open Link", "Copy Code", "Cancel"]
                    },
                ),
                (None, SignIn::Failed(reason)) => {
                    let mut msg = vec!["Sign-in failed:".into(), reason.clone()];
                    let btns = if show_offline_field {
                        msg.insert(0, format!("Playing offline as {}", self.username));
                        vec!["Set Username", "Try Again", leave]
                    } else {
                        vec!["Try Again", leave]
                    };
                    (msg, None, btns)
                }
                (None, SignIn::Done { .. }) => unreachable!("handled above"),
            };

        let gs = self.gui_scale(screen_w, screen_h);
        let fs = common::FONT_SIZE * gs;
        let code_fs = fs * CODE_SCALE;
        let btn_h = common::BTN_H * gs;
        let field_h = FIELD_H * gs;
        let gap = BTN_GAP * gs;
        let n = buttons.len() as f32;
        // Narrower than usual where the row wouldn't fit the window.
        let btn_w = ((screen_w - (n + 1.0) * gap) / n).min(ACCOUNT_BTN_W * gs);
        let spacing = 8.0 * gs;
        let cx = common::gui_half_width(screen_w, gs);
        let code_h = code.as_ref().map_or(0.0, |_| code_fs + spacing);
        let offline_h = if show_offline_field {
            field_h + spacing
        } else {
            0.0
        };
        let column_h =
            (fs + spacing) * lines.len() as f32 + code_h + offline_h + 2.0 * spacing + btn_h;
        let mut y = common::gui_centered(screen_h, column_h / gs, gs);

        let mut elements = vec![MenuElement::BlurBackground];
        let mut any_hovered = false;
        for line in lines {
            elements.push(MenuElement::Text {
                x: cx,
                y,
                text: line,
                scale: fs,
                color: WHITE,
                centered: true,
            });
            y += fs + spacing;
        }
        if let Some(code) = code {
            elements.push(MenuElement::Text {
                x: cx,
                y,
                text: code,
                scale: code_fs,
                color: WHITE,
                centered: true,
            });
            y += code_fs + spacing;
        }

        let mut enter_submit_offline = false;
        if show_offline_field {
            let field_w = (FORM_W * gs).min(screen_w - 2.0 * gap);
            let field_x = common::gui_centered(screen_w, field_w / gs, gs);
            if input.clicked {
                if common::hit_test(input.cursor, [field_x, y, field_w, field_h]) {
                    self.focus = None;
                } else if self.focused_field == Some(0) {
                    self.focused_field = None;
                    self.offline_name_field.set_focused(false);
                }
            }
            self.text_field(
                &mut elements,
                TextTarget::OfflineName,
                0,
                input,
                field_x,
                y,
                field_w,
                field_h,
                fs,
                gs,
                text_width_fn,
            );
            enter_submit_offline = self.focused_field == Some(0)
                && input.enter
                && super::is_valid_offline_username(self.offline_name_field.value());
            y += field_h + spacing;
        }
        y += 2.0 * spacing;

        let valid_offline = super::is_valid_offline_username(self.offline_name_field.value());
        if self.focused_field.is_none() {
            self.focus_advance(input);
        }
        let mut ctx = self.make_focus_ctx(input);
        if self.focused_field.is_some() {
            ctx.activate = false;
        }
        let mut pressed = None;
        let row_x = common::gui_centered(screen_w, (n * btn_w + (n - 1.0) * gap) / gs, gs);
        for (i, label) in buttons.into_iter().enumerate() {
            let x = row_x + (i as f32) * (btn_w + gap);
            let active = label != "Set Username" || valid_offline;
            if push_button_f(
                &mut elements,
                &mut ctx,
                &mut any_hovered,
                input.cursor,
                input.clicked,
                x,
                y,
                btn_w,
                btn_h,
                gs,
                label,
                active,
            ) {
                pressed = Some(label);
            }
        }
        self.finish_focus(&ctx);
        if enter_submit_offline {
            pressed = Some("Set Username");
        }

        let mut action = MenuAction::None;
        match pressed {
            Some("Set Username") if valid_offline => {
                let name = self.offline_name_field.value().trim().to_owned();
                self.save_offline_username(name.clone(), key_bindings);
                self.username = name.clone();
                self.close_account(key_bindings);
                action = MenuAction::OfflineUsername(name);
            }
            Some("Sign In" | "Try Again") => self.start_sign_in(),
            Some("Open Again") => {
                if let SignIn::Browser(url) = &*self.sign_in.read() {
                    crate::util::open_url(url);
                }
            }
            Some("Copy Code") => {
                if let SignIn::Code(code) = &*self.sign_in.read() {
                    common::set_clipboard(&code.user_code);
                }
            }
            Some("Open Link") => {
                if let SignIn::Code(code) = &*self.sign_in.read() {
                    crate::util::open_url(&code.verification_uri);
                }
            }
            Some("Sign Out") => {
                action = MenuAction::Account {
                    account: None,
                    by_player: true,
                }
            }
            Some("Cancel") => self.cancel_sign_in(),
            Some("Back") => self.close_account(key_bindings),
            Some("Quit") => action = MenuAction::Quit,
            _ => {}
        }

        MainMenuResult {
            elements,
            action,
            cursor_pointer: any_hovered,
            clicked_button: (input.clicked && any_hovered) || ctx.fired,
        }
    }""",
        "account.rs offline username input and action",
    )
    replace_once(
        account_rs,
        """        menu.set_account("Tester".into(), None, &key_bindings);
        assert!(matches!(menu.screen, Screen::Account));
    }
}""",
        """        menu.set_account("Tester".into(), None, &key_bindings);
        assert!(matches!(menu.screen, Screen::Account));
    }

    #[test]
    fn offline_username_can_be_saved_from_the_account_screen() {
        let dir =
            std::env::temp_dir().join(format!("pomme-offline-username-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let mut key_bindings = KeyBindings::default();
        let mut menu = test_menu(dir.to_str().unwrap(), &mut key_bindings);
        menu.open_account(&key_bindings);
        menu.offline_name_field
            .set_value("Alex_Offline", f32::INFINITY, &|_| 0.0);
        menu.focused_field = Some(0);
        let submit = MenuInput {
            enter: true,
            ..Default::default()
        };
        let res = menu.build(W, H, &submit, &mut key_bindings, text_width);
        assert!(matches!(
            res.action,
            MenuAction::OfflineUsername(ref name) if name == "Alex_Offline"
        ));
        assert_eq!(menu.username, "Alex_Offline");
        assert!(matches!(menu.screen, Screen::Main));
        assert_eq!(
            super::saved_offline_username(&dir).as_deref(),
            Some("Alex_Offline")
        );
        std::fs::remove_dir_all(&dir).ok();
    }
}""",
        "account.rs offline username unit test",
    )


def patch_packaging(root: Path, repo_url: str) -> None:
    desktop = root / "packaging" / "linux" / "pomme.desktop"
    desktop.write_text(
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=Pomme Offline\n"
        "Comment=Minecraft client (Rust/Vulkan, offline & online support)\n"
        "Exec=pomme-client\n"
        "Icon=pomme\n"
        "Categories=Game;\n"
        "Terminal=false\n",
        encoding="utf-8",
    )

    linux_sh = root / "packaging" / "linux.sh"
    replace_once(
        linux_sh,
        'appdir="$stage/Pomme.AppDir"\nmkdir -p "$appdir/usr/bin" "$(dirname "$out")"\ncp "$bundle"/* "$appdir/usr/bin/"',
        'appdir="$stage/PommeOffline.AppDir"\n'
        'mkdir -p "$appdir/usr/bin" "$appdir/usr/share/licenses/pomme-offline" "$(dirname "$out")"\n'
        'cp "$bundle"/* "$appdir/usr/bin/"\n'
        'for lic in LICENSE LICENSE-AGPL-3.0 THIRD_PARTY_LICENSES.md; do\n'
        '  [ -f "$here/../$lic" ] && cp "$here/../$lic" "$appdir/usr/share/licenses/pomme-offline/"\n'
        "done",
        "packaging/linux.sh bundle licenses in AppImage",
    )

    iss = root / "packaging" / "windows" / "pomme.iss"
    iss_text = iss.read_text(encoding="utf-8").replace("\r\n", "\n")
    if DOWNSTREAM_APP_ID not in iss_text:
        replace_once(
            iss,
            """AppId={{22F91093-7D94-4FA4-9045-1F5CBA3D82D5}
AppName=Pomme
AppVersion={#AppVersion}
AppPublisher=PommeMC
AppPublisherURL=https://github.com/PommeMC/Client
DefaultDirName={localappdata}\\Programs\\Pomme""",
            f"""AppId={DOWNSTREAM_APP_ID}
AppName=Pomme Offline
AppVersion={{#AppVersion}}
AppPublisher=Pomme Offline (Downstream of PommeMC)
AppPublisherURL={repo_url}
DefaultDirName={{localappdata}}\\Programs\\PommeOffline""",
            "packaging/windows/pomme.iss distinct AppId and install path",
        )
        replace_once(
            iss,
            'Source: "..\\..\\pomme-client\\third-party\\OpenAL-Soft-*.txt"; DestDir: "{app}\\uninstall"; Flags: ignoreversion',
            'Source: "..\\..\\pomme-client\\third-party\\OpenAL-Soft-*.txt"; DestDir: "{app}\\uninstall"; Flags: ignoreversion\n'
            'Source: "..\\..\\LICENSE"; DestDir: "{app}\\uninstall"; Flags: ignoreversion\n'
            'Source: "..\\..\\LICENSE-AGPL-3.0"; DestDir: "{app}\\uninstall"; Flags: ignoreversion\n'
            'Source: "..\\..\\THIRD_PARTY_LICENSES.md"; DestDir: "{app}\\uninstall"; Flags: ignoreversion',
            "packaging/windows/pomme.iss bundle GPL/AGPL licenses",
        )
        replace_once(
            iss,
            """[Icons]
Name: "{autoprograms}\\Pomme"; Filename: "{app}\\pomme-client.exe"
Name: "{autodesktop}\\Pomme"; Filename: "{app}\\pomme-client.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\\pomme-client.exe"; Description: "{cm:LaunchProgram,Pomme}"; Flags: nowait postinstall skipifsilent""",
            """[Icons]
Name: "{autoprograms}\\Pomme Offline"; Filename: "{app}\\pomme-client.exe"
Name: "{autodesktop}\\Pomme Offline"; Filename: "{app}\\pomme-client.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\\pomme-client.exe"; Description: "{cm:LaunchProgram,Pomme Offline}"; Flags: nowait postinstall skipifsilent""",
            "packaging/windows/pomme.iss icons and launch label",
        )


def patch_licensing_and_cleanup(root: Path, repo_url: str, upstream_tag: str | None) -> None:
    steel_license = root / "third_party" / "SteelMC" / "LICENSE"
    if not steel_license.is_file():
        raise PatchError(
            f"Missing required submodule license at {steel_license}; "
            "ensure `git submodule update --init --recursive` was run."
        )
    agpl_copy = root / "LICENSE-AGPL-3.0"
    shutil.copyfile(steel_license, agpl_copy)

    third_party = root / "THIRD_PARTY_LICENSES.md"
    tp_text = third_party.read_text(encoding="utf-8").replace("\r\n", "\n")
    if DOWNSTREAM_MARKER not in tp_text:
        tag_note = f" (`{upstream_tag}`)" if upstream_tag else ""
        today = dt.date.today().isoformat()
        notice = (
            f"## {DOWNSTREAM_MARKER}\n\n"
            f"This distribution (**Pomme Offline**, <{repo_url}>) is a modified downstream build\n"
            f"of **Pomme** (<https://github.com/PommeMC/Client>{tag_note}), licensed under the\n"
            "**GNU General Public License v3.0 or later (GPL-3.0-or-later)** (`LICENSE`), combined\n"
            "for integrated singleplayer support with **SteelMC**\n"
            "(<https://github.com/Steel-Foundation/SteelMC>), licensed under the\n"
            "**GNU Affero General Public License v3.0 or later (AGPL-3.0-or-later)**\n"
            "(`LICENSE-AGPL-3.0` and `third_party/SteelMC/LICENSE`), pursuant to GPLv3 Section 13.\n\n"
            f"Downstream modifications applied ({today}, GPLv3 Section 5 / AGPLv3 Section 5 notice):\n"
            "- Reused Pomme's offline development launch path in optimized release builds so local\n"
            "  usernames, singleplayer, and offline-mode multiplayer work without mandatory\n"
            "  Microsoft login, while preserving optional Microsoft authentication for online-mode\n"
            "  servers.\n"
            "- Added an in-menu offline username field persisted in user settings.\n"
            "- Disabled automatic self-overwriting from upstream `PommeMC/Client` releases and\n"
            "  isolated Windows installer identifiers so upstream updates cannot overwrite this\n"
            "  downstream client.\n\n"
            "No proprietary Minecraft code or assets are bundled with this source or binary\n"
            "distribution.\n\n"
        )
        tp_text = tp_text.replace(
            "# Third-Party Licenses\n\n",
            "# Third-Party Licenses\n\n" + notice,
            1,
        )
        third_party.write_text(tp_text, encoding="utf-8")

    # Ensure local/CI staging directories are git-ignored.
    gitignore = root / ".gitignore"
    gi_text = gitignore.read_text(encoding="utf-8").replace("\r\n", "\n")
    for entry in ["/dist", "/bundle", "/openal"]:
        if entry not in gi_text.splitlines():
            gi_text = gi_text.rstrip("\n") + f"\n{entry}\n"
    gitignore.write_text(gi_text, encoding="utf-8")

    # Remove upstream-only GitHub workflows/dependabot so upstream schedules or PR bots
    # never run in the downstream repository, while preserving `.github/actions/setup-rust`.
    for rel in [
        ".github/dependabot.yml",
        ".github/FUNDING.yml",
        ".github/workflows/auto-assign.yml",
        ".github/workflows/ci.yml",
        ".github/workflows/conflicts.yml",
        ".github/workflows/pr-tags.yml",
        ".github/workflows/release-client.yml",
        ".github/workflows/steel-bump.yml",
    ]:
        p = root / rel
        if p.exists():
            p.unlink()


def verify_invariants(root: Path) -> None:
    # 1. Upstream release auto-updater URL must never exist in Rust source.
    for crate in ["pomme-install/src", "pomme-client/src"]:
        for rs in (root / crate).rglob("*.rs"):
            content = rs.read_text(encoding="utf-8")
            if "PommeMC/Client/releases" in content:
                raise PatchError(f"Invariant failed: upstream release URL still present in {rs}")

    # 2. Both GPL-3.0 and AGPL-3.0 full license texts must be present.
    for required in ["LICENSE", "LICENSE-AGPL-3.0", "THIRD_PARTY_LICENSES.md"]:
        p = root / required
        if not p.is_file() or p.stat().st_size < 1000:
            raise PatchError(f"Invariant failed: missing or truncated {required}")

    # 3. No proprietary Minecraft client/server JARs or extracted game asset packs bundled.
    allowed_jars = {(root / "pomme-android/gradle/wrapper/gradle-wrapper.jar").resolve()}
    for jar in root.rglob("*.jar"):
        if ".git" in jar.parts or "target" in jar.parts:
            continue
        if jar.resolve() not in allowed_jars:
            raise PatchError(f"Invariant failed: unexpected JAR file bundled: {jar}")

    forbidden_asset_dirs = [
        root / "reference",
        root / "third_party/SteelMC/steel-utils/build_assets/builtin_datapacks",
    ]
    for d in forbidden_asset_dirs:
        if d.exists():
            raise PatchError(f"Invariant failed: proprietary/extracted asset directory exists: {d}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "target",
        nargs="?",
        default=".",
        help="Path to the Pomme checkout root to patch (default: current directory)",
    )
    parser.add_argument(
        "--repo-url",
        default="https://github.com/muzammilshafique/pomme-offline",
        help="Downstream GitHub repository URL for attribution and installer metadata",
    )
    parser.add_argument(
        "--upstream-tag",
        default=None,
        help="Upstream release tag being patched (e.g. client-v0.2.16+26.3)",
    )
    args = parser.parse_args()

    root = Path(args.target).resolve()
    if not (root / "Cargo.toml").is_file() or not (root / "pomme-client").is_dir():
        raise SystemExit(f"{root} does not look like a Pomme workspace checkout")

    patch_pomme_install(root)
    patch_update_rs(root)
    patch_lib_and_app(root)
    patch_menu_and_account(root)
    patch_packaging(root, args.repo_url)
    patch_licensing_and_cleanup(root, args.repo_url, args.upstream_tag)
    verify_invariants(root)
    print(f"Successfully applied and verified Pomme Offline downstream changes in {root}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
