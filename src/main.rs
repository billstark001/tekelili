mod cli;
mod server;

fn main() -> anyhow::Result<()> {
    cli::run()
}
