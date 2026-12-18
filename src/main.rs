mod cli;
mod preferences;
mod server;

fn main() -> anyhow::Result<()> {
    cli::run()
}
