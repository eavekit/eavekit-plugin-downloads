from sqlalchemy import JSON, BigInteger, Boolean, Column, Integer, LargeBinary, MetaData, String, Table, Text, UniqueConstraint

meta = MetaData()
# 一个项目的一个渠道。来源和公钥一起盖了印记，光改数据库改不了从哪里取
channel = Table(
    "downloads_channel", meta,
    Column("id", Integer, primary_key=True),
    Column("project", String(40), nullable=False), Column("name", String(40), nullable=False),
    Column("follow", String(20), nullable=False),  # 除了推送，还从哪拉：none 不拉，latest 最新的正式版，branch 一个分支
    Column("repo", String(140), nullable=False),  # 从哪个 GitHub 仓库拉，写成「所有者/仓库」
    Column("place", String(200), nullable=False),  # 分支名
    Column("keys", JSON, nullable=False),  # 公钥，一把或几把。空的是没有签名，只收推送
    Column("seal", String(200), nullable=False, default=""),
    Column("open", Boolean, nullable=False, default=True),  # 关着就不对外
    Column("current", Integer),  # 对外的是哪一版，downloads_version 的编号
    Column("skip", String(80), nullable=False, default=""),  # 手动退回时跳过的版本，比它新的才自动换
    Column("checked", BigInteger),  # 上次去看是什么时候，毫秒
    Column("problem", String(300), nullable=False, default=""),
    Column("said", Text),  # problem 的其他语言
    Column("urgent", Boolean, nullable=False, default=False),  # 签名不对这类，马上告诉站长；连不上先等等
    Column("since", BigInteger),  # 从什么时候开始一直不成
    UniqueConstraint("project", "name"),
)
# 一版。清单原样存着，换回这一版时照着写出去
version = Table(
    "downloads_version", meta,
    Column("id", Integer, primary_key=True),
    Column("channel", Integer, nullable=False, index=True),
    Column("version", String(80), nullable=False),
    Column("manifest", LargeBinary, nullable=False),
    Column("signed", LargeBinary),  # 没有签名的是空
    Column("files", JSON, nullable=False),  # [{name, size, sha256}]
    Column("ready", Boolean, nullable=False),  # 文件齐了没有
    Column("by", String(10), nullable=False),  # push 推来的，pull 拉来的，hand 手动传的
    Column("at", BigInteger, nullable=False),
)
# 旧版本留几版，每个渠道各算各的。project 空着的是总的，没单独定过的项目照它。0 是全部留着，一条都没有也是全部留着
keep = Table("downloads_keep", meta, Column("project", String(40), primary_key=True), Column("versions", Integer, nullable=False))
# 推送用的凭据，只存哈希。一把管一个项目的几个渠道
token = Table(
    "downloads_token", meta,
    Column("id", Integer, primary_key=True), Column("project", String(40), nullable=False), Column("names", JSON, nullable=False),
    Column("hash", String(64), nullable=False, unique=True), Column("tail", String(4), nullable=False),
    Column("at", BigInteger, nullable=False), Column("used", BigInteger),
)
# 每天每个文件发出去多少字节，次数用它除以文件大小
count = Table(
    "downloads_count", meta,
    Column("day", String(10), primary_key=True), Column("project", String(40), primary_key=True),
    Column("name", String(40), primary_key=True), Column("file", String(200), primary_key=True),
    Column("size", BigInteger, nullable=False), Column("bytes", BigInteger, nullable=False),
    Column("refused", Integer, nullable=False),  # 人太多，回了 429 的次数
)
# 线路清单，只有一行。sources 是空的，就是站长没改过，用插件自带的
line = Table(
    "downloads_line", meta,
    Column("id", Integer, primary_key=True), Column("version", Integer, nullable=False), Column("at", BigInteger, nullable=False),
    Column("sources", JSON(none_as_null=True)),  # 和 sources.json 里的一样
    Column("checks", JSON, nullable=False),  # {来源/镜像/类型: {at, ms, speed, sha256, wrong, since, good}}，上次试的结果，good 是最近一次通的时候
)
# 日志读到哪了
mark = Table(
    "downloads_mark", meta,
    Column("path", Text().with_variant(String(500), "mysql", "mariadb"), primary_key=True), Column("file", String(40), nullable=False),
    Column("place", BigInteger, nullable=False),
)
